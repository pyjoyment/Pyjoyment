# The files of the application, in the place of an image of its own: the script as a secret, which holds 64 KiB, or every
# file of the directory in a bucket
locals {
  app    = "${path.module}/app"
  files  = fileset(local.app, "**/*.{py,ep,css,js,svg,png,html}")
  secret = var.mount == "secret" ? 1 : 0
  bucket = var.mount == "bucket" ? 1 : 0

  # The hash of the files, which deploys a new revision when one of them changes
  hash = substr(sha256(join("", [for f in sort(local.files) : filesha256("${local.app}/${f}")])), 0, 12)
}

resource "google_project_service" "this" {
  for_each = toset(["run.googleapis.com", "secretmanager.googleapis.com", "storage.googleapis.com"])

  service = each.value

  # Other resources of the project can need them
  disable_on_destroy = false
}

resource "google_secret_manager_secret" "app" {
  count = local.secret

  secret_id = var.name

  replication {
    auto {}
  }

  depends_on = [google_project_service.this]
}

resource "google_secret_manager_secret_version" "app" {
  count = local.secret

  secret      = google_secret_manager_secret.app[0].id
  secret_data = file("${local.app}/app.py")
}

resource "google_secret_manager_secret_iam_member" "app" {
  count = local.secret

  secret_id = google_secret_manager_secret.app[0].id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.this.member
}

resource "google_storage_bucket" "app" {
  count = local.bucket

  # The names of the buckets are the same for all projects
  name                        = "${var.project}-${var.name}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true

  depends_on = [google_project_service.this]
}

resource "google_storage_bucket_object" "app" {
  for_each = var.mount == "bucket" ? local.files : toset([])

  name   = each.value
  bucket = google_storage_bucket.app[0].name
  source = "${local.app}/${each.value}"
}

resource "google_storage_bucket_iam_member" "app" {
  count = local.bucket

  bucket = google_storage_bucket.app[0].name
  role   = "roles/storage.objectViewer"
  member = google_service_account.this.member
}
