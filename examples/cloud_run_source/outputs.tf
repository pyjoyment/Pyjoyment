output "url" {
  description = "The URL of the service, for TEST_CLOUD_RUN_SOURCE_URL"
  value       = google_cloud_run_v2_service.this.uri
}

output "source" {
  description = "The archive of the service"
  value       = "gs://${google_storage_bucket.source.name}/${google_storage_bucket_object.source.name}"
}

output "service" {
  description = "The name of the service, for gcloud run services logs read"
  value       = google_cloud_run_v2_service.this.name
}

output "region" {
  description = "The region of the resources, for the commands of gcloud"
  value       = var.region
}
