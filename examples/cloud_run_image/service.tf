# The identity of the application, which reads only its secret or its bucket, in the place of the default one of Compute
# Engine, which can have the role of an editor of the project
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

    # A bucket is mounted in the second generation of the environment only
    execution_environment = "EXECUTION_ENVIRONMENT_GEN2"

    labels = {
      app = local.hash
    }

    volumes {
      name = "app"

      dynamic "secret" {
        for_each = google_secret_manager_secret_version.app
        content {
          secret = google_secret_manager_secret.app[0].secret_id

          items {
            path    = "app.py"
            version = secret.value.version
          }
        }
      }

      dynamic "gcs" {
        for_each = google_storage_bucket.app
        content {
          bucket    = gcs.value.name
          read_only = true
        }
      }
    }

    containers {
      # In /app, in the operating mode "production"
      image = var.image

      # The file of a secret passes for a terminal, so "python app.py" would run it line by line, as the interactive
      # interpreter does, which ends a function at its first empty line; "-m" imports it
      command = ["python"]
      args    = ["-m", "app", "prefork"]

      volume_mounts {
        name       = "app"
        mount_path = "/app"
      }

      # The port that PORT gives the server
      ports {
        container_port = 8080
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

      # Below the 10 seconds that Cloud Run gives an instance to stop
      env {
        name  = "PYJO_GRACEFUL_TIMEOUT"
        value = "8"
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = true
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

  depends_on = [
    google_project_service.this,
    google_secret_manager_secret_iam_member.app,
    google_storage_bucket_iam_member.app,
    google_storage_bucket_object.app,
  ]
}
