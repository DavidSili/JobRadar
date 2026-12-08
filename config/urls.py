from django.contrib import admin
from django.urls import path

from apps.jobs.views import (
    JobList,
    SourceList,
    dashboard,
    source_list,
    update_job_tracking,
)

urlpatterns = [
    path("", dashboard, name="jobs"),
    path("jobs/<int:pk>/tracking/", update_job_tracking, name="job-tracking"),
    path("sources/", source_list, name="sources"),
    path("api/jobs/", JobList.as_view(), name="api-jobs"),
    path("api/sources/", SourceList.as_view(), name="api-sources"),
    path("admin/", admin.site.urls),
]
