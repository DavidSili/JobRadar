from django.contrib import admin
from django.urls import path

from apps.jobs.views import JobList, SourceList, dashboard, source_list

urlpatterns = [
    path("", dashboard, name="jobs"),
    path("sources/", source_list, name="sources"),
    path("api/jobs/", JobList.as_view(), name="api-jobs"),
    path("api/sources/", SourceList.as_view(), name="api-sources"),
    path("admin/", admin.site.urls),
]
