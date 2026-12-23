output "url" {
  description = "The URL of the function, for TEST_CLOUD_RUN_FUNCTIONS_URL"
  value       = google_cloudfunctions2_function.this.service_config[0].uri
}

output "service" {
  description = "The name of the service of the function, for gcloud run services logs read"
  value       = google_cloudfunctions2_function.this.name
}

output "region" {
  description = "The region of the resources, for the commands of gcloud"
  value       = var.region
}
