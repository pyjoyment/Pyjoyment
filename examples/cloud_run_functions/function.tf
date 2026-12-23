# The identity of the function, without any role, in the place of the default one of Compute Engine, which can have the
# role of an editor of the project
resource "google_service_account" "this" {
  account_id   = var.name
  display_name = "Cloud Run function ${var.name}"
}

# The API of Cloud Functions, which builds the function and deploys it as a service of Cloud Run. The service alone,
# google_cloud_run_v2_service, only describes the build in its build_config, and needs an image that is built already
resource "google_cloudfunctions2_function" "this" {
  name     = var.name
  location = var.region

  build_config {
    runtime           = var.runtime
    entry_point       = "hello"
    docker_repository = google_artifact_registry_repository.this.id
    service_account   = google_service_account.build.id

    source {
      storage_source {
        bucket = google_storage_bucket.source.name
        object = google_storage_bucket_object.source.name
      }
    }

    # Cloud Run applies the security updates of the base image itself, without a new build
    automatic_update_policy {}
  }

  service_config {
    service_account_email = google_service_account.this.email
    available_cpu         = "1"
    available_memory      = "512Mi"
    max_instance_count    = var.max_instances

    # The most time of a request, also of a stream of events
    timeout_seconds = 300

    # A request has a thread of Functions Framework, as WSGI blocks it
    max_instance_request_concurrency = var.threads

    environment_variables = {
      THREADS = var.threads

      # The script gives its WSGI application to the function, in the place of its commands
      PYJO_WSGI = "1"
      PYJO_MODE = "production"

      # The scheme and the address of the client are those of the headers of the proxy of Cloud Run
      PYJO_REVERSE_PROXY = "1"

      # Lines of JSON, whose severity and fields Cloud Logging reads
      PYJO_LOG_FORMAT = "json"
    }
  }

  depends_on = [google_project_iam_member.build, google_project_service.this]
}

# A function has no option to leave out the check of the invoker, as a service has, so anyone gets the role
resource "google_cloud_run_v2_service_iam_member" "public" {
  count = var.public ? 1 : 0

  name     = google_cloudfunctions2_function.this.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}
