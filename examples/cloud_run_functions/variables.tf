variable "project" {
  description = "The ID of the project of Google Cloud"
  type        = string
}

variable "region" {
  description = "The region of the function, of its source and of its image"
  type        = string
  default     = "europe-central2"
}

variable "name" {
  description = "The name of the function and of the other resources"
  type        = string
  default     = "pyjoyment-function"
}

variable "runtime" {
  description = "The runtime of the function, with its Python"
  type        = string
  default     = "python315"
}

variable "public" {
  description = "Whether anyone calls the function, or only who has the role roles/run.invoker"
  type        = bool
  default     = true
}

variable "threads" {
  description = "The number of the threads of the function, and of the requests that an instance gets at the same time"
  type        = number
  default     = 8
}

variable "max_instances" {
  description = "The most instances of the function, which bound its cost"
  type        = number
  default     = 2
}
