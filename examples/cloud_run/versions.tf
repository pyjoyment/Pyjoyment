terraform {
  required_version = "~> 1.13.0"

  # The providers are not locked, so that they are the newest of their versions
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 4.0"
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

# The access token of the same credentials, for the registry of the images, which is ephemeral, so that the state does
# not have it
ephemeral "google_client_config" "this" {}

# The Docker of this machine, which builds the image and pushes it
provider "docker" {
  registry_auth {
    address  = local.registry
    username = "oauth2accesstoken"
    password = ephemeral.google_client_config.this.access_token
  }
}
