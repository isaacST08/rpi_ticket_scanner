# RPi Ticket Scanner

A program for scanning tickets made by
[ticket](https://codeberg.org/isaacST08/ticket) for the Raspberry Pi 4B to then
be synced with to-do lists in a Home Assistant server.

# Parts and Requirements

- Raspberry Pi 4b (others might work two, but this is what I used),
- Raspberry Pi Camera Module,
- Raspberry Pi Camera Module Cable,
- A suitable Raspberry Pi CPU cooler (it will get a bit toasty),
- Raspberry Pi Case (custom case coming soon),
- Raspberry Pi power supply,
- Ethernet cable (Optional, just for RPi networking),
- 1 Green LED,
- 1 Red LED,
- 2 300-500 Ohm resistors (adjust based on how bright you want the LEDs to be),
- 1 Push button,
- Hobbyist DIY blank circuit board,
- Home Assistant Server,
- 3D Printer (For the custom case),
- ESC/POS Printer.

# Installation

## Main Device

For the main ticket scanner program, on the main Raspberry Pi, run:

```
cd
git clone https://codeberg.org/isaacST08/rpi_ticket_scanner
cd rpi_ticket_scanner
sudo ./install.sh
```

## Home Assistant Side

For the Home Assistant side you must first install
[pyscript](https://hacs-pyscript.readthedocs.io/en/latest/).

Then, you must install the [ticket](https://codeberg.org/isaacST08/ticket)
binary, depending on your hardware you will have to compile this from source.
Once compiled, move the binary to `/root/config/custom_bin/ticket` on the Home
Assistant server device.

Then, create a shell command service for `ticket` by adding the following to
your `configuration.yaml`:

```
shell_command:
    print_ticket: "/config/custom_bin/ticket -i <YOUR_PRINTER_IP_ADDRESS> --width <YOUR_PRINTER_WIDTH> {{ args }}
```

Replace `<YOUR_PRINTER_IP_ADDRESS>` with the IP address of your ESC/POS printer.
Replace `<YOUR_PRINTER_WIDTH>` with the width in pixels that your printer can
print. If you have a regular sized printer you can likely omit `--width`
entirely and just use the default of `576` (72mm * 8pt), otherwise, adjust the
value until the tickets are just filling the whole width of the printer.
However, do not replace `{{ args }}` with anything; this is how Home Assistant
passes args to the `ticket` command.

Then, run the following commands on the HA server:

```
mkdir -p /root/config/pyscript/scripts/tickets
mkdir -p /root/config/pyscript/modules
```

Then copy the file from
`.../rpi_ticket_scanner/ha_pyscript/rpi_ticket_scanner.py` from this repo over
to `/root/config/pyscript/scripts/tickets/rpi_ticket_scanner.py` on the Home
Assistant server. Lastly, copy
`.../rpi_ticket_scanner/ha_pyscript/tickets_lib.py` to
`/root/config/pyscript/modules/tickets_lib.py`.

This is all that is needed to get this project working. However, you may want
to-do lists to automatically print of tickets, rather than doing it manually
(this is Home Assistant after all). You can either choose to create your own
automation or you can start with mine by copying
`.../rpi_ticket_scanner/ha_pyscript/todo_lists.py` to
`/root/config/pyscript/scripts/tickets/todo_lists.py`. This includes functions
and services to automatically print of tickets that are made in a to-do list, as
well as fetch events from my university deliverables calendar, and generate
tickets for them when they come within two weeks. You will have to adapt the
file and rename the entity IDs for the calendars and to-do lists. If you have
the shopping list integration, then that should work out-of-the-box, but it
doesn't produce QR codes so it won't help you with your new scanner.
