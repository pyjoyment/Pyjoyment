terraform {
  required_version = "~> 1.13.0"

  # The provider is not locked, so that it is the newest of its versions
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.0"
    }
  }
}

# The Application Default Credentials, as "gcloud auth application-default login" makes them
provider "google" {
  project = var.project
  region  = var.region

  default_labels = {
    name = var.name
  }
}
