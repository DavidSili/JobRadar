from datetime import date

from django.core.paginator import Paginator
from django.shortcuts import render
from rest_framework import generics, serializers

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
    elif audience == "ivana":
        jobs = jobs.filter(relevant_ivana=True)
    try:
        day = date.fromisoformat(params.get("date", ""))
    except ValueError:
        day = None
    if day:
        jobs = jobs.filter(first_seen__date=day)
    return jobs


def dashboard(request):
    page = Paginator(filtered_jobs(request.GET), 30).get_page(request.GET.get("page"))
    template = (
        "jobs/results.html"
        if request.headers.get("HX-Request") == "true"
        else "jobs/dashboard.html"
    )
    return render(request, template, {"page": page})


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
