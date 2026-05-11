
# Change these based on your setup.
HA_SERVER_SSH_ID = ha_server
RPI_TICKET_SCANNER_SSH_ID = rpiticket

PYSCRIPT_SRC = ./ha_pyscript
PYSCRIPT_DEST = /root/config/pyscript

install_ha_scripts:
	scp ${PYSCRIPT_SRC}/tickets_lib.py ${HA_SERVER_SSH_ID}:${PYSCRIPT_DEST}/modules/
	scp ${PYSCRIPT_SRC}/todo_lists.py ${HA_SERVER_SSH_ID}:${PYSCRIPT_DEST}/scripts/tickets/
	scp ${PYSCRIPT_SRC}/rpi_ticket_scanner.py ${HA_SERVER_SSH_ID}:${PYSCRIPT_DEST}/scripts/tickets/

