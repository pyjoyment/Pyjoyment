terraform {
  required_version = "~> 1.13.0"

  # The providers are not locked, so that they are the newest of their versions
  required_providers {
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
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
