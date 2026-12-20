terraform {
  required_version = "~> 1.17"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
  backend "azurerm" {
    container_name   = "tfstate"
    key              = "prod.tfstate"
    use_oidc         = true
    use_azuread_auth = true
  }
}

provider "azurerm" {
  features {}
}

data "azurerm_resource_group" "prod" {
  name = var.resource_group
}

data "azurerm_user_assigned_identity" "vm" {
  name                = "id-vm-prod"
  resource_group_name = var.resource_group
}

locals {
  location = data.azurerm_resource_group.prod.location
  fqdn     = azurerm_public_ip.prod.fqdn
}

resource "azurerm_virtual_network" "prod" {
  name                = "vnet-prod"
  address_space       = ["10.20.0.0/16"]
  location            = local.location
  resource_group_name = var.resource_group
}

resource "azurerm_subnet" "prod" {
  name                 = "snet-k3s"
  resource_group_name  = var.resource_group
  virtual_network_name = azurerm_virtual_network.prod.name
  address_prefixes     = ["10.20.1.0/24"]
}

resource "azurerm_network_security_group" "prod" {
  name                = "nsg-prod"
  location            = local.location
  resource_group_name = var.resource_group

  security_rule {
    name                       = "web"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_ranges    = ["80", "443"]
    source_address_prefix      = "Internet"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "ssh-admin"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.admin_cidr
    destination_address_prefix = "*"
  }
}

# Défense en profondeur : le NSG s'applique aussi au sous-réseau, pas seulement à la carte réseau
resource "azurerm_subnet_network_security_group_association" "prod" {
  subnet_id                 = azurerm_subnet.prod.id
  network_security_group_id = azurerm_network_security_group.prod.id
}

resource "azurerm_public_ip" "prod" {
  name                = "pip-prod"
  location            = local.location
  resource_group_name = var.resource_group
  allocation_method   = "Static"
  sku                 = "Standard"
  domain_name_label   = var.dns_label
}

resource "azurerm_network_interface" "prod" {
  name                = "nic-prod"
  location            = local.location
  resource_group_name = var.resource_group

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.prod.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.prod.id
  }
}

resource "azurerm_network_interface_security_group_association" "prod" {
  network_interface_id      = azurerm_network_interface.prod.id
  network_security_group_id = azurerm_network_security_group.prod.id
}

resource "azurerm_linux_virtual_machine" "prod" {
  name                  = "vm-prod"
  location              = local.location
  resource_group_name   = var.resource_group
  size                  = var.vm_size
  admin_username        = "azureuser"
  network_interface_ids = [azurerm_network_interface.prod.id]
  secure_boot_enabled   = true
  vtpm_enabled          = true

  # Aucune extension : elles s'exécutent en root sur la VM
  allow_extension_operations = false

  custom_data = base64encode(templatefile("${path.module}/cloud-init.yaml", {
    key_vault  = var.key_vault_name
    acme_email = var.acme_email
  }))

  admin_ssh_key {
    username   = "azureuser"
    public_key = var.ssh_public_key
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [data.azurerm_user_assigned_identity.vm.id]
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 30
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }

  depends_on = [azurerm_network_interface_security_group_association.prod]
}

output "fqdn" {
  value = local.fqdn
}

output "ssh" {
  value = "ssh azureuser@${local.fqdn}"
}
