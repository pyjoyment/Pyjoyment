# The identity of the application, without any role, in the place of the default one of Compute Engine, which can have
# the role of an editor of the project
resource "google_service_account" "this" {
  account_id   = var.name
  display_name = "Cloud Run service ${var.name}"
}

resource "google_cloud_run_v2_service" "this" {
  name                 = var.name
  location             = var.region
  deletion_protection  = false
  invoker_iam_disabled = var.public

  # Cloud Run keeps no maximum with the manual scaling, so a plan would set it again each time
  scaling {
    scaling_mode          = var.enabled ? "AUTOMATIC" : "MANUAL"
    manual_instance_count = var.enabled ? null : 0
    max_instance_count    = var.enabled ? var.max_instances : null
  }

  template {
    service_account = google_service_account.this.email

    # The most time of a request, also of a stream of events and of a WebSocket
    timeout = "300s"

    containers {
      image = "${local.image}@${docker_registry_image.app.sha256_digest}"

      # The port that PORT gives the server
      ports {
        container_port = 8080
      }

      env {
        name  = "PYJO_MODE"
        value = "production"
      }

      # The scheme and the address of the client are those of the headers of the proxy of Cloud Run
      env {
        name  = "PYJO_REVERSE_PROXY"
        value = "1"
      }

      # Lines of JSON, whose severity and fields Cloud Logging reads
      env {
        name  = "PYJO_LOG_FORMAT"
        value = "json"
      }

      env {
        name  = "PYJO_WORKERS"
        value = var.workers
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = !var.cpu_always
        startup_cpu_boost = true
      }

      # No request comes to the instance before the application is ready
      startup_probe {
        period_seconds    = 1
        timeout_seconds   = 1
        failure_threshold = 30

        http_get {
          path = "/health/ready"
        }
      }

      # A new instance replaces one whose application does not answer
      liveness_probe {
        period_seconds    = 30
        timeout_seconds   = 5
        failure_threshold = 3

        http_get {
          path = "/health/live"
        }
      }
    }
  }

  depends_on = [google_project_service.this]
}
