# The image of the Dockerfile of "generate dockerfile" in the directory of the application, in a registry of its own.
# Its tag is the hash of the files of the application, so that the same files change nothing, and a change of them is
# a new image and a new revision of the service
locals {
  app      = "${path.module}/app"
  registry = "${var.region}-docker.pkg.dev"

  files = setunion(
    fileset(local.app, "**/*.{py,ep,html,css,js,toml,lock}"),
    ["Dockerfile", ".dockerignore"],
  )
  hash = sha256(join("", [for file in local.files : "${file}:${filesha256("${local.app}/${file}")}"]))
}

resource "google_project_service" "this" {
  for_each = toset(["artifactregistry.googleapis.com", "run.googleapis.com"])

  service = each.value

  # Other resources of the project can need them
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "this" {
  repository_id = var.name
  location      = var.region
  format        = "DOCKER"

  depends_on = [google_project_service.this]
}

locals {
  image = "${local.registry}/${var.project}/${google_artifact_registry_repository.this.repository_id}/app"
}

# Cloud Run runs images for x86-64 only, also when this machine is ARM
resource "docker_image" "app" {
  name     = "${local.image}:${substr(local.hash, 0, 12)}"
  platform = "linux/amd64"

  build {
    context  = local.app
    platform = "linux/amd64"
  }
}

# An image of an older revision stays in the registry, until the registry goes away
resource "docker_registry_image" "app" {
  name          = docker_image.app.name
  keep_remotely = true
}
