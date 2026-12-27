variable "project" {
  description = "The ID of the project of Google Cloud"
  type        = string
}

variable "region" {
  description = "The region of the service and of its image"
  type        = string
  default     = "europe-central2"
}

variable "name" {
  description = "The name of the service, of its image and of the other resources"
  type        = string
  default     = "pyjoyment"
}

variable "enabled" {
  description = "Whether the service runs, or stays with all its resources, scaled to zero, and answers no requests"
  type        = bool
  default     = true
}

variable "public" {
  description = "Whether anyone calls the service, or only who has the role roles/run.invoker"
  type        = bool
  default     = true
}

variable "workers" {
  description = "The number of the workers of the server, for the CPU of the instance"
  type        = number
  default     = 2
}

variable "cpu_always" {
  description = "Whether the instance has its CPU between the requests too, and is billed for all its life"
  type        = bool
  default     = false
}

variable "max_instances" {
  description = "The most instances of the service, which bound its cost"
  type        = number
  default     = 2
}
