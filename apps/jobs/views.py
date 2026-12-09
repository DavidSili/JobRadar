from datetime import date

from django.core.paginator import Paginator
from django.db.models import Case, Exists, OuterRef, Prefetch, Q, Value, When
from django.db.models.functions import Lower
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import generics, serializers

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.sources.models import Person, Source

AUDIENCE_OPTIONS = (("me", "Za tebe"),)
AVAILABILITY_OPTIONS = (("active", "Aktuelni"), ("closed", "Istekli"))
JOB_TABS = (
    ("active", "Aktuelni oglasi"),
    ("applied", "Aplicirano"),
    ("expired", "Istekli"),
    ("unwanted", "Nepoželjni"),
)


def person_match(people):
    return Exists(people.filter(relevant_jobs=OuterRef("pk")))


def filtered_jobs(params, *, unwanted=False):
    people = Person.objects.filter(enabled=True)
    jobs = (
        Job.objects.filter(unwanted=unwanted)
        .select_related("source__company")
        .prefetch_related(Prefetch("relevant_people", queryset=people))
    )
    term = params.get("q", "").strip()
    if term:
        jobs = jobs.filter(title__icontains=term) | jobs.filter(
            source__company__name__icontains=term
        )
    audiences = set() if unwanted else set(params.getlist("audience"))
    audience_query = Q(relevant=True) if "me" in audiences else Q()
    people_slugs = {
        value.removeprefix("person-")
        for value in audiences
        if value.startswith("person-")
    }
    if "ivana" in audiences:
        people_slugs.add("ivana")
    if people_slugs:
        audience_query |= Q(person_match(people.filter(slug__in=people_slugs)))
    if "both" in audiences:
        audience_query |= Q(relevant=True) & Q(
            person_match(people.filter(slug="ivana"))
        )
    if "unrecommended" in audiences:
        audience_query |= Q(relevant=False) & ~Q(person_match(people))
    jobs = jobs.filter(audience_query)
    try:
        day = date.fromisoformat(params.get("date", ""))
    except ValueError:
        day = None
    if day:
        jobs = jobs.filter(first_seen__date=day)
    return jobs


DEFAULT_JOB_SORT = "relevant"
JOB_SORTS = {
    "relevant": (
        "Relevantni prvo",
        (
            Case(
                When(
                    Q(relevant=True)
                    | Q(person_match(Person.objects.filter(enabled=True))),
                    then=Value(0),
                ),
                default=Value(1),
            ),
            "-first_seen",
            "-pk",
        ),
    ),
    "newest": ("Najnovije pronađeni", ("-first_seen", "-pk")),
    "oldest": ("Najranije pronađeni", ("first_seen", "pk")),
    "title": ("Naslov (A–Z)", (Lower("title"), "pk")),
    "company": (
        "Kompanija (A–Z)",
        (Lower("source__company__name"), "-first_seen", "-pk"),
    ),
}


def dashboard(request):
    filters = request.GET
    today = timezone.localdate()
    job_tab = filters.get("tab")
    if job_tab not in dict(JOB_TABS):
        job_tab = "active"
    jobs = filtered_jobs(filters, unwanted=job_tab == "unwanted")

    selected_availability = (
        set(filters.getlist("availability")) & dict(AVAILABILITY_OPTIONS).keys()
    )
    if job_tab == "applied":
        jobs = jobs.filter(tracking=Job.Tracking.APPLIED)
        if len(selected_availability) == 1:
            jobs = jobs.filter(is_active="active" in selected_availability)
    elif job_tab != "unwanted":
        jobs = jobs.filter(is_active=job_tab == "active").exclude(
            tracking=Job.Tracking.APPLIED
        )
        if filters.get("show_hidden") != "1":
            jobs = jobs.exclude(tracking=Job.Tracking.DISMISSED)

    if filters.get("new") == "1":
        jobs = jobs.filter(first_seen__date=today)
    if filters.get("location", "").strip():
        jobs = jobs.filter(location__icontains=filters["location"].strip())
    selected_companies = {
        int(company)
        for company in filters.getlist("company")
        if company.isascii() and company.isdecimal() and len(company) <= 18
    }
    if selected_companies:
        jobs = jobs.filter(source__company_id__in=selected_companies)

    sort = filters.get("sort", DEFAULT_JOB_SORT)
    if sort not in JOB_SORTS:
        sort = DEFAULT_JOB_SORT
    jobs = jobs.order_by(*JOB_SORTS[sort][1])
    page = Paginator(jobs, 30).get_page(filters.get("page"))
    template = (
        "jobs/results.html"
        if request.headers.get("HX-Request") == "true"
        else "jobs/dashboard.html"
    )
    return render(
        request,
        template,
        {
            "page": page,
            "job_tab": job_tab,
            "job_tabs": JOB_TABS,
            "today": today,
            "sort": sort,
            "sort_options": JOB_SORTS.items(),
            "audience_options": (
                *AUDIENCE_OPTIONS,
                *(
                    (f"person-{person.slug}", person.name)
                    for person in Person.objects.filter(enabled=True)
                ),
                ("unrecommended", "Nepreporučeni"),
            ),
            "availability_options": AVAILABILITY_OPTIONS,
            "selected_audiences": filters.getlist("audience"),
            "selected_availability": selected_availability,
            "selected_companies": selected_companies,
            "companies": Company.objects.filter(source__jobs__isnull=False)
            .distinct()
            .order_by("name", "pk"),
        },
    )


@require_POST
def update_job_tracking(request, pk):
    tracking = request.POST.get("tracking")
    if tracking not in Job.Tracking.values:
        return HttpResponseBadRequest("Nepoznat status oglasa.")
    if not Job.objects.filter(pk=pk).update(tracking=tracking):
        raise Http404
    query = request.GET.urlencode()
    url = reverse("jobs")
    return redirect(f"{url}?{query}" if query else url)


def source_list(request):
    sources = Source.objects.select_related("company").order_by("company__name")
    statuses = (
        Source.objects.filter(enabled=True)
        .order_by("status")
        .values_list("status", flat=True)
        .distinct()
    )
    options = [(f"status:{status}", status) for status in statuses]
    if Source.objects.filter(enabled=False).exists():
        options.append(("disabled", "Isključeno"))

    selected = set(request.GET.getlist("status")) & {value for value, _ in options}
    if selected:
        predicate = Q(
            enabled=True,
            status__in=[
                value.removeprefix("status:")
                for value in selected
                if value != "disabled"
            ],
        )
        if "disabled" in selected:
            predicate |= Q(enabled=False)
        sources = sources.filter(predicate)

    return render(
        request,
        "sources.html",
        {
            "sources": sources,
            "status_options": options,
            "selected_statuses": selected,
        },
    )


class JobSerializer(serializers.ModelSerializer):
    company = serializers.CharField(source="source.company.name", read_only=True)
    relevant_people = serializers.SlugRelatedField(
        many=True, read_only=True, slug_field="slug"
    )
    relevant_ivana = serializers.SerializerMethodField()

    def get_relevant_ivana(self, job):
        return any(person.slug == "ivana" for person in job.relevant_people.all())

    class Meta:
        model = Job
        fields = (
            "id",
            "company",
            "title",
            "url",
            "body",
            "location",
            "shift",
            "employment_type",
            "work_mode",
            "flexible_hours",
            "first_seen",
            "relevant",
            "relevant_ivana",
            "relevant_people",
        )


class JobList(generics.ListAPIView):
    serializer_class = JobSerializer

    def get_queryset(self):
        return filtered_jobs(self.request.query_params)


class SourceSerializer(serializers.ModelSerializer):
    company = serializers.CharField(source="company.name", read_only=True)

    class Meta:
        model = Source
        fields = (
            "id",
            "company",
            "career_url",
            "enabled",
            "status",
            "error",
            "checked_at",
            "last_success_at",
        )


class SourceList(generics.ListAPIView):
    serializer_class = SourceSerializer
    queryset = Source.objects.select_related("company").order_by("company__name")
