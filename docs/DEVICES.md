# Devices and platform limits

Every attached device is **simulated** today. The application keeps the parts around a driver (which devices a
register has, what was sent to each, whether it worked, the error and retry); the driver itself is one function,
`_deliver` in `backend/app/hardware/service.py`. No real printer, drawer, scale or terminal has been tested.

| Device | What the application does now | What a real one needs | Browser limit |
| --- | --- | --- | --- |
| Receipt printer | Queues the receipt text, folded to 24 to 48 characters | ESC/POS over a local print agent, WebUSB or the network | A web page cannot open a network socket to a printer. The system print dialog (the Print button) works today with any printer the computer knows |
| Kitchen printer | Gets newly sent items for its station; a printer with no station takes the rest | Same as above, reachable from the server or a local agent | Same as above |
| Label printer | Can be set up and tested. Shelf labels print through the system print dialog | The maker's label language, or the system driver | None for the system dialog |
| Cash drawer | Opens after a cash sale; any other opening needs a reason and, by default, a manager. Each opening is audited | Usually the drawer is wired to the receipt printer and opened with an ESC/POS pulse | Needs the printer path above |
| Customer display | Real: `/display` follows the basket on a second screen of the same computer | Nothing for a second monitor. A separate tablet would need a relay through the server | Works only within one browser on one computer |
| Payment terminal | Simulated in payments, including decline and lost reply | A provider account and its terminal SDK | Depends on the provider |
| Weighing scale | Price-embedded barcodes work. Reading a scale is simulated | Web Serial or a local agent | Web Serial is missing from Safari and Firefox |
| RFID reader | Can be set up and tested | A reader that types like a keyboard works with the search box; others need an agent | None for keyboard readers |
| Barcode scanner | Works: scanners that type like a keyboard | Nothing | None |

## Platforms

The till needs a current Chromium, Firefox or Safari with IndexedDB and service workers. Direct device access
(WebUSB, Web Serial) is Chromium only, so shops that need it should use Chrome or Edge on Windows, Linux,
ChromeOS or Android, or run a local print agent.
