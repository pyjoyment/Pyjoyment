# The source of the function in a bucket, which Cloud Build makes an image of, in a registry of its own. The name of the
# source has the hash of its files, so that a change of them is a new build and a new revision of the function
resource "google_project_service" "this" {
  for_each = toset([
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudfunctions.googleapis.com",
    "run.googleapis.com",
    "storage.googleapis.com",
  ])

  service = each.value

  # Other resources of the project can need them
  disable_on_destroy = false
}

data "archive_file" "source" {
  type             = "zip"
  output_path      = "${path.module}/dist/function.zip"
  output_file_mode = "0644"

  dynamic "source" {
    for_each = fileset("${path.module}/function", "**/*.{py,txt,ep,html,css,js}")

    content {
      filename = source.value
      content  = file("${path.module}/function/${source.value}")
    }
  }
}

resource "google_storage_bucket" "source" {
  # The names of the buckets are the same for all projects
  name                        = "${var.project}-${var.name}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true

  depends_on = [google_project_service.this]
}

resource "google_storage_bucket_object" "source" {
  name   = "function-${substr(data.archive_file.source.output_sha256, 0, 12)}.zip"
  bucket = google_storage_bucket.source.name
  source = data.archive_file.source.output_path
}

resource "google_artifact_registry_repository" "this" {
  repository_id = var.name
  location      = var.region
  format        = "DOCKER"

  depends_on = [google_project_service.this]
}

# The identity of the build, in the place of the default one of Compute Engine. It reads the source, writes the image and
# the log of the build
resource "google_service_account" "build" {
  account_id   = "${var.name}-build"
  display_name = "Build of the Cloud Run function ${var.name}"
}

resource "google_project_iam_member" "build" {
  project = var.project
  role    = "roles/run.builder"
  member  = google_service_account.build.member
}
