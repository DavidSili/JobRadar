from datetime import date

from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import Lower
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import generics, serializers

from apps.companies.models import Company
from apps.jobs.models import Job
from apps.sources.models import Source


def filtered_jobs(params):
    jobs = Job.objects.select_related("source__company")
    term = params.get("q", "").strip()
    if term:
        jobs = jobs.filter(title__icontains=term) | jobs.filter(
            source__company__name__icontains=term
        )
    audience = params.get("audience")
    if audience == "me":
        jobs = jobs.filter(relevant=True)
    elif audience == "both":
        jobs = jobs.filter(relevant=True, relevant_ivana=True)
    elif audience == "ivana":
        jobs = jobs.filter(relevant_ivana=True)
    try:
        day = date.fromisoformat(params.get("date", ""))
    except ValueError:
        day = None
    if day:
        jobs = jobs.filter(first_seen__date=day)
    return jobs


JOB_SORTS = {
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
    jobs = filtered_jobs(filters)
    availability = filters.get("availability")
    if availability == "active":
        jobs = jobs.filter(is_active=True)
    elif availability == "closed":
        jobs = jobs.filter(is_active=False)
    elif availability != "all":
        jobs = jobs.filter(Q(is_active=True) | Q(tracking=Job.Tracking.APPLIED))

    status = filters.get("tracking")
    if status in Job.Tracking.values:
        jobs = jobs.filter(tracking=status)
    if filters.get("new") == "1":
        jobs = jobs.filter(first_seen__date=today)
    if filters.get("location", "").strip():
        jobs = jobs.filter(location__icontains=filters["location"].strip())
    if (
        (company := filters.get("company", "")).isascii()
        and company.isdecimal()
        and len(company) <= 18
    ):
        jobs = jobs.filter(source__company_id=int(company))

    sort = filters.get("sort", "newest")
    if sort not in JOB_SORTS:
        sort = "newest"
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
            "today": today,
            "sort": sort,
            "sort_options": JOB_SORTS.items(),
            "tracking_options": Job.Tracking.choices,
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
    return render(request, "sources.html", {"sources": sources})


class JobSerializer(serializers.ModelSerializer):
    company = serializers.CharField(source="source.company.name", read_only=True)

    class Meta:
        model = Job
        fields = (
            "id",
            "company",
            "title",
            "url",
            "body",
            "location",
            "first_seen",
            "relevant",
            "relevant_ivana",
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
