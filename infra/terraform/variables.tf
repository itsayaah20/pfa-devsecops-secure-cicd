variable "resource_group" { type = string }
variable "key_vault_name" { type = string }
variable "dns_label" { type = string }
variable "vm_size" { type = string }
variable "ssh_public_key" { type = string }
variable "acme_email" { type = string }

variable "admin_cidr" {
  type        = string
  description = "Votre IP publique en /32, seule autorisée en SSH"
  validation {
    condition     = can(cidrhost(var.admin_cidr, 0)) && var.admin_cidr != "0.0.0.0/0"
    error_message = "admin_cidr doit être une adresse précise, par exemple 196.0.0.1/32."
  }
}
