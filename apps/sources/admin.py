import re

from django import forms
from django.contrib import admin
from django.db.models import Case, CharField, Count, F, Q, Sum, Value, When
from django.utils.html import format_html

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.matching.rules import matches
from apps.scraping.models import ScanRun, ScrapeBatch
from apps.sources.forms import SourceForm
from apps.sources.models import MatchingRules, Person, Source


class SourceInline(admin.StackedInline):
    model = Source
    form = SourceForm
    fields = ("enabled", "career_url", "options", "status", "error")
    readonly_fields = ("status", "error")
    extra = 0
    max_num = 1
    can_delete = False
    show_change_link = True


class SourceStatusFilter(admin.SimpleListFilter):
    title = "Status"
    parameter_name = "source_status"

    def lookups(self, request, model_admin):
        statuses = (
            model_admin.get_queryset(request)
            .order_by("display_status")
            .values_list("display_status", flat=True)
            .distinct()
        )
        return [
            ("no_source", "Bez izvora") if status is None else (status, status)
            for status in statuses
        ]

    def queryset(self, request, queryset):
        status = self.value()
        if status == "no_source":
            return queryset.filter(source__isnull=True)
        if status:
            return queryset.filter(display_status=status)
        return queryset


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    inlines = (SourceInline,)
    search_fields = ("name",)
    list_filter = (SourceStatusFilter,)
    change_list_template = "admin/companies/company/change_list.html"
    list_display = (
        "company_name",
        "source_status",
        "last_check",
        "last_success",
    )
    list_select_related = ("source",)
    ordering = ("name",)

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        context = getattr(response, "context_data", None)
        if context and (changelist := context.get("cl")):
            columns = (
                ("company_name", "Naziv (A-Z)", "Naziv (Z-A)"),
                ("source_status", "Status (A-Z)", "Status (Z-A)"),
                (
                    "last_check",
                    "Poslednja provera (najstarije prvo)",
                    "Poslednja provera (najnovije prvo)",
                ),
                (
                    "last_success",
                    "Poslednji uspeh (najstarije prvo)",
                    "Poslednji uspeh (najnovije prvo)",
                ),
            )
            choices = []
            for field, ascending, descending in columns:
                index = changelist.list_display.index(field)
                choices.extend(((str(index), ascending), (f"-{index}", descending)))
            context["company_sort_choices"] = choices
            context["company_sort"] = request.GET.get("o", choices[0][0])
            context["company_sort_query"] = [
                (key, value)
                for key, values in request.GET.lists()
                if key not in {"o", "p"}
                for value in values
            ]
        return response

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                display_status=Case(
                    When(source__enabled=False, then=Value("Isključeno")),
                    default=F("source__status"),
                    output_field=CharField(),
                )
            )
        )

    @admin.display(description="Naziv", ordering="name")
    def company_name(self, company):
        return company.name

    @admin.display(description="Status", ordering="display_status", empty_value="—")
    def source_status(self, company):
        source = getattr(company, "source", None)
        if source and source.error:
            return format_html(
                "{}<br><small>{}</small>", company.display_status, source.error
            )
        return company.display_status

    @admin.display(
        description="Poslednja provera", ordering="source__checked_at", empty_value="—"
    )
    def last_check(self, company):
        source = getattr(company, "source", None)
        return source.checked_at if source else None

    @admin.display(
        description="Poslednji uspeh",
        ordering="source__last_success_at",
        empty_value="—",
    )
    def last_success(self, company):
        source = getattr(company, "source", None)
        return source.last_success_at if source else None


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    form = SourceForm
    list_display = ("company_name", "source_status", "last_check", "last_success")
    list_select_related = ("company",)
    ordering = ("company__name",)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                display_status=Case(
                    When(enabled=False, then=Value("Isključeno")),
                    default=F("status"),
                    output_field=CharField(),
                )
            )
        )

    @admin.display(description="Naziv", ordering="company__name")
    def company_name(self, source):
        return source.company.name

    @admin.display(description="Status", ordering="display_status")
    def source_status(self, source):
        if source.error:
            return format_html(
                "{}<br><small>{}</small>", source.display_status, source.error
            )
        return source.display_status

    @admin.display(description="Poslednja provera", ordering="checked_at")
    def last_check(self, source):
        return source.checked_at

    @admin.display(description="Poslednji uspeh", ordering="last_success_at")
    def last_success(self, source):
        return source.last_success_at


class PersonForm(forms.ModelForm):
    class Meta:
        model = Person
        fields = "__all__"
        help_texts = {"pattern": "Regularni izraz koji se primenjuje na naslov oglasa."}

    def clean_pattern(self):
        pattern = self.cleaned_data["pattern"]
        try:
            re.compile(pattern, re.I)
        except re.error as error:
            raise forms.ValidationError(str(error)) from error
        return pattern


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    form = PersonForm
    list_display = ("name", "enabled")
    list_filter = ("enabled",)

    def get_prepopulated_fields(self, request, obj=None):
        return {} if obj else {"slug": ("name",)}

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if (
            not change
            or "pattern" in form.changed_data
            or "enabled" in form.changed_data
        ):
            jobs = Job.objects.values_list("pk", "title").iterator()
            obj.relevant_jobs.set(
                pk for pk, title in jobs if obj.enabled and matches(title, obj.pattern)
            )


class MatchingRulesForm(forms.ModelForm):
    class Meta:
        model = MatchingRules
        fields = "__all__"
        labels = {"unwanted_terms": "Nepoželjni oglasi"}
        help_texts = {
            "unwanted_terms": "Jedna reč ili naziv firme po redu. Proverava se naslov oglasa i naziv kompanije.",
            "personal_exclusions": "Jedna rec ili izraz po redu. Proverava se ceo izraz u naslovu oglasa, bez razlikovanja velikih i malih slova.",
        }

    def clean_personal(self):
        pattern = self.cleaned_data["personal"]
        try:
            re.compile(pattern, re.I)
        except re.error as error:
            raise forms.ValidationError(str(error)) from error
        return pattern


@admin.register(MatchingRules)
class MatchingRulesAdmin(admin.ModelAdmin):
    form = MatchingRulesForm

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.pk != 1:
            return
        update_fields = []
        if not change or {"personal", "personal_exclusions"}.intersection(
            form.changed_data
        ):
            update_fields.append("relevant")
        if not change or "unwanted_terms" in form.changed_data:
            update_fields.append("unwanted")
        if not update_fields:
            return

        changed_jobs = []
        jobs = Job.objects.select_related("source__company")
        for job in jobs.iterator():
            values = {}
            if "relevant" in update_fields:
                values["relevant"] = obj.recommends(job.title)
            if "unwanted" in update_fields:
                values["unwanted"] = obj.marks_unwanted(
                    job.title, job.source.company.name
                )
            if any(getattr(job, field) != value for field, value in values.items()):
                for field, value in values.items():
                    setattr(job, field, value)
                changed_jobs.append(job)
        Job.objects.bulk_update(changed_jobs, update_fields)


class ScanResultInline(admin.TabularInline):
    model = ScanRun
    fields = (
        "source",
        "started_at",
        "status",
        "pages",
        "jobs_found",
        "new_jobs",
        "error",
        "detail_errors",
    )
    readonly_fields = fields
    ordering = ("source__company__name", "started_at")
    extra = 0
    can_delete = False
    show_change_link = True

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("source__company")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ScrapeBatch)
class ScrapeBatchAdmin(admin.ModelAdmin):
    list_display = (
        "started_at",
        "finished_at",
        "trigger",
        "status",
        "checked",
        "skipped",
        "issues",
        "new_jobs",
    )
    list_filter = ("trigger", "status")
    readonly_fields = (
        "started_at",
        "finished_at",
        "trigger",
        "status",
        "historical_date",
        "error",
    )
    inlines = (ScanResultInline,)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                checked_count=Count("runs", filter=~Q(runs__status="skipped")),
                skipped_count=Count("runs", filter=Q(runs__status="skipped")),
                issue_count=Count(
                    "runs", filter=~Q(runs__status__in=("ok", "empty", "skipped"))
                ),
                new_count=Sum("runs__new_jobs", default=0),
            )
        )

    @admin.display(description="Provereno", ordering="checked_count")
    def checked(self, batch):
        return batch.checked_count

    @admin.display(description="Preskočeno", ordering="skipped_count")
    def skipped(self, batch):
        return batch.skipped_count

    @admin.display(description="Sa greškom ili bez potvrde", ordering="issue_count")
    def issues(self, batch):
        return batch.issue_count

    @admin.display(description="Novi oglasi", ordering="new_count")
    def new_jobs(self, batch):
        return batch.new_count

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(ScanRun)
