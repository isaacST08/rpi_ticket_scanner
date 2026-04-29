#!/bin/bash

if [[ $EUID -ne 0 ]]; then
  echo "This script must be run as root"
  exit 1
fi

src_dir="$(pwd)"

ENV_VARS_FILE="/etc/rpi-ticket-scanner/config"
SYSD_SERV_FILE="/etc/systemd/system/rpi-ticket-scanner.service"

mkdir -p "/etc/rpi-ticket-scanner"

printf "\nInstalling system dependencies...\n"
apt-get update
apt-get install -y python3-rpi.gpio python3-picamera2 v4l-utils libcamera-dev libcamera-tools libcamera-v4l2 python3-libcamera

printf "\nGenerating evironment variables...\n"
# Check if the file that stores the environment variables already exists.
# If it does, ask the user if they would like to overwrite it.
create_env_vars=1
if [[ -f "${ENV_VARS_FILE}" ]]; then
  read -p "Enviroment variables for HASS_URL and HASS_ACCESS_TOKEN already exist, would you like to overwrite them? [y|N]: " res
  if [[ "${res,,}" != "Y" ]]; then
    create_env_vars=0
  fi
fi

# Create the environment variables file, if requested or doesn't exist.
if [[ $create_env_vars -eq 1 ]]; then
  read -p "Enter your Home Assistant server URL: " hass_url
  read -sp "Enter your Home Assistant access token (hidden): " hass_access_token

  printf "\nBoth of these values can be updated in the file \"%s\"\n" "${ENV_VARS_FILE}"

  printf 'HASS_URL=\"%s\"\nHASS_ACCESS_TOKEN=\"%s\"' "${hass_url}" "${hass_access_token}" >"${ENV_VARS_FILE}"
fi

printf "\nGenerating python virtual environment...\n"
if [[ ! -d "${src_dir}/.venv" ]]; then
  runuser $(id 1000 -nu) -c "python3 -m venv --system-site-packages \"${src_dir}/.venv\""
fi

printf "\nInstalling rpi-ticket-scanner...\n"
runuser $(id 1000 -nu) -c "\"${src_dir}/.venv/bin/pip\" install -e \"${src_dir}/.\""

printf "\nSetting up systemd service...\n"

printf '\
[Unit]
Description=RPi Ticket Scanner
After=network.target

[Service]
Type=simple
User=1000
Group=1000
WorkingDirectory=%s
ExecStart=%s/.venv/bin/rpi-ticket-scanner
Restart=on-failure
StandardOutput=syslog
StandardError=syslog
SyslogIdentifier=rpi_ticket_scanner
EnvironmentFile=%s

[Install]
WantedBy=multi-user.target
' "${src_dir}" "${src_dir}" "${ENV_VARS_FILE}" >"${SYSD_SERV_FILE}"

systemctl daemon-reload
systemctl enable rpi-ticket-scanner.service
systemctl start rpi-ticket-scanner.service

printf "\nDone!\n"
