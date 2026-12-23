"""
Window of the weather station of microbit-projects: estacion-thingspeak.exe on Windows.

The user writes the channel number, the write API key and the seconds between uploads
and chooses where the data comes from, in one of two tabs: "Fichero" (a data file, picked with the mouse) or "USB"
(the port of the micro:bit). "Empezar a enviar" starts the upload and "Parar" stops it;
the log at the bottom tells how it goes.

The window does not upload anything itself: it runs the command line (cli.py) in
another process and shows what it writes, so what the window does is what the order
`estacion-thingspeak fichero ...` or `estacion-thingspeak usb ...` does. Only the
check of a data file, which has nothing to upload, is done here. The texts are in
Spanish: the users are children of about 11 who follow the instructions of
microbit-projects.
"""

import contextlib
import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from microbit_projects_tools.cli_runner import (
    CliRun,
    Line,
    file_arguments,
    usb_arguments,
)
from microbit_projects_tools.ports import (
    device_name_of,
    find_microbit_ports,
    list_serial_ports,
)
from microbit_projects_tools.upload import (
    DEFAULT_INTERVAL_S,
    MINIMUM_INTERVAL_S,
    STATION_FIELDS,
    STATION_LABELS,
    UPLOAD_TIME,
    UploadSettingsError,
    check_api_key,
    check_channel_id,
    check_file,
    check_interval,
    verify_data_file,
)

TITLE = "Estación meteorológica → ThingSpeak"
FILE_TYPES = [
    ("Ficheros de datos", "*.json *.txt *.csv"),
    ("Todos los ficheros", "*.*"),
]
POLL_MS = 100
"""How often the window reads the lines of the order that is running."""

FILE_TAB = 0
USB_TAB = 1
"""Positions of the tabs "Fichero" and "USB"."""


class App:
    """
    The window.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.lines: queue.Queue[Line] = queue.Queue()
        self.run: CliRun | None = None

        root.title(TITLE)
        root.minsize(620, 760)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.channel_id = tk.StringVar()
        self.api_key = tk.StringVar()
        self.show_key = tk.BooleanVar(value=False)
        self.interval = tk.StringVar(value=f"{DEFAULT_INTERVAL_S:g}")
        self.file_path = tk.StringVar()
        self.port = tk.StringVar()
        self.inputs: list[ttk.Entry | ttk.Checkbutton | ttk.Button | ttk.Combobox] = []

        self._build()
        self._refresh_ports()
        root.after(POLL_MS, self._poll)

    # --- Layout -----------------------------------------------------------------

    def _build(self) -> None:
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)

        channel_box = ttk.LabelFrame(frame, text="1. Tu canal de ThingSpeak", padding=8)
        channel_box.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        channel_box.columnconfigure(1, weight=1)
        ttk.Label(channel_box, text="Número del canal (Channel ID)").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=1
        )
        channel_entry = ttk.Entry(channel_box, textvariable=self.channel_id)
        channel_entry.grid(row=0, column=1, sticky="ew", pady=1)
        ttk.Label(channel_box, text="Clave de escritura (Write API Key)").grid(
            row=1, column=0, sticky="w", padx=(0, 8), pady=1
        )
        self.key_entry = ttk.Entry(channel_box, textvariable=self.api_key, show="•")
        self.key_entry.grid(row=1, column=1, sticky="ew", pady=1)
        show = ttk.Checkbutton(
            channel_box, text="Ver", variable=self.show_key, command=self._toggle_key
        )
        show.grid(row=1, column=2, padx=(8, 0))
        self.inputs += [channel_entry, self.key_entry, show]

        fields_box = ttk.LabelFrame(
            frame, text="2. Qué guarda cada campo del canal", padding=8
        )
        fields_box.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(
            fields_box,
            text="La línea de la micro:bit lleva en cada medida el nombre de su campo "
            "(field2, field3...). El programa lo sube al campo con ese número.",
            wraplength=560,
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        meaning = ["Field 1: hora de subida (la pone el programa)"]
        meaning += [
            f"Field {number}: {label}" for number, label in STATION_LABELS.items()
        ]
        ttk.Label(fields_box, text="    ".join(meaning), wraplength=560).grid(
            row=1, column=0, sticky="w"
        )

        self.tabs = ttk.Notebook(frame)
        self.tabs.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self._build_file_tab()
        self._build_usb_tab()

        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.start_button = ttk.Button(
            buttons, text="▶  Empezar a enviar", command=self.start
        )
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            buttons, text="■  Parar", command=self.stop, state="disabled"
        )
        self.stop_button.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Borrar mensajes", command=self._clear_log).pack(
            side="right"
        )

        frame.rowconfigure(4, weight=1)
        self.log = ScrolledText(
            frame, height=12, wrap="word", state="disabled", font="TkDefaultFont"
        )
        self.log.grid(row=4, column=0, sticky="nsew")
        self.log.tag_configure("error", foreground="#b00020")
        self.log.tag_configure("ok", foreground="#1b5e20")

    def _build_file_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=8)
        tab.columnconfigure(1, weight=1)
        self.tabs.add(tab, text="Fichero")

        ttk.Label(tab, text="Segundos entre envíos").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        spinbox = ttk.Spinbox(
            tab,
            textvariable=self.interval,
            from_=MINIMUM_INTERVAL_S,
            to=3600,
            increment=5,
            width=8,
        )
        spinbox.grid(row=0, column=1, sticky="w")
        ttk.Label(
            tab,
            text=f"{MINIMUM_INTERVAL_S:g} como mínimo: ThingSpeak tira los datos que "
            "llegan más deprisa.",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))

        ttk.Label(tab, text="Fichero de datos").grid(
            row=2, column=0, sticky="w", padx=(0, 8)
        )
        ttk.Entry(tab, textvariable=self.file_path, state="readonly").grid(
            row=2, column=1, sticky="ew"
        )
        choose = ttk.Button(tab, text="Elegir fichero…", command=self._choose_file)
        choose.grid(row=2, column=2, padx=(8, 0))
        self.inputs += [spinbox, choose]

    def _build_usb_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=8)
        tab.columnconfigure(1, weight=1)
        self.tabs.add(tab, text="USB")

        ttk.Label(tab, text="Puerto de la micro:bit").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        self.port_box = ttk.Combobox(tab, textvariable=self.port)
        self.port_box.grid(row=0, column=1, sticky="ew")
        search = ttk.Button(
            tab, text="Buscar puertos", command=lambda: self._refresh_ports(True)
        )
        search.grid(row=0, column=2, padx=(8, 0))
        ttk.Label(
            tab,
            text="Mira el cable cada segundo y sube la última línea que llega. Cierra "
            "MakeCode en el navegador, o se queda con el cable.",
            wraplength=560,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.inputs += [self.port_box, search]

    def _toggle_key(self) -> None:
        self.key_entry.configure(show="" if self.show_key.get() else "•")

    def _refresh_ports(self, announce: bool = False) -> None:
        """
        Looks for the serial ports and, if exactly one is a micro:bit, picks it.

        Args:
            announce: Whether to tell the result in the log; not done when the window
                opens.
        """
        ports = list_serial_ports()
        microbits = find_microbit_ports(ports)
        self.port_box.configure(values=[port.label for port in ports])
        if len(microbits) == 1:
            self.port.set(microbits[0].label)
            if announce:
                self.write(f"La micro:bit está en {microbits[0].device}.", "ok")
        elif announce and microbits:
            self.write("Hay varias micro:bit enchufadas. Elige la tuya.", "error")
        elif announce:
            self.write(
                "No veo la micro:bit. Comprueba que está enchufada con un cable de "
                "datos y vuelve a pulsar Buscar puertos.",
                "error",
            )

    def _choose_file(self) -> None:
        current = Path(self.file_path.get()) if self.file_path.get() else None
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="Elige el fichero de datos",
            filetypes=FILE_TYPES,
            initialdir=current.parent if current else Path.cwd(),
        )
        if chosen:
            self.file_path.set(str(Path(chosen)))
            self._verify_file()

    def _verify_file(self) -> None:
        """
        Checks the format of the chosen file and tells the result in the log.
        """
        variables = [name for name in STATION_FIELDS.values() if name != UPLOAD_TIME]
        verification = verify_data_file(Path(self.file_path.get()), variables)
        if verification.is_valid:
            self.write(
                f"El fichero está bien: {verification.line_count} líneas con datos.",
                "ok",
            )
        for problem in verification.problems:
            self.write(f"Aviso: {problem}", "error")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def write(self, text: str, tag: str | None = None) -> None:
        """
        Adds a line to the log at the bottom of the window.
        """
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", (tag,) if tag else ())
        self.log.see("end")
        self.log.configure(state="disabled")

    # --- Upload -----------------------------------------------------------------

    def start(self) -> None:
        """
        Checks the settings and runs the order of the command line.
        """
        if self.run is not None:
            return
        try:
            channel_id = check_channel_id(self.channel_id.get())
            api_key = check_api_key(self.api_key.get())
            if self.tabs.index("current") == FILE_TAB:
                file_path = check_file(self.file_path.get())
                interval_s = check_interval(self.interval.get())
                arguments = file_arguments(channel_id, file_path, interval_s)
            else:
                port = device_name_of(self.port.get())
                if not port:
                    raise UploadSettingsError(
                        "Elige el puerto de la micro:bit, por ejemplo COM3."
                    )
                arguments = usb_arguments(channel_id, port)
        except UploadSettingsError as error:
            messagebox.showerror("Falta algo", str(error), parent=self.root)
            return

        try:
            self.run = CliRun(arguments, api_key, self.lines)
        except OSError as error:
            messagebox.showerror(
                "No puedo empezar",
                f"No puedo arrancar el programa de envío: {error.strerror or error}.",
                parent=self.root,
            )
            return
        self._set_running(True)
        self.run.start()

    def stop(self) -> None:
        """
        Stops the order; the buttons change once it has stopped.
        """
        if self.run is not None:
            self.stop_button.configure(state="disabled")
            self.run.stop()

    def close(self) -> None:
        """
        Stops the order, if needed, and closes the window.
        """
        if self.run is not None:
            self.run.stop()
        self.root.destroy()

    def _set_running(self, running: bool) -> None:
        for widget in self.inputs:
            widget.configure(state="disabled" if running else "normal")
        self.tabs.tab(
            1 - self.tabs.index("current"), state=("disabled" if running else "normal")
        )
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def _poll(self) -> None:
        while True:
            try:
                kind, value = self.lines.get_nowait()
            except queue.Empty:
                break
            self._handle(kind, value)
        self.root.after(POLL_MS, self._poll)

    def _handle(self, kind: str, value: str | int | None) -> None:
        if kind == "out":
            self.write(str(value), "ok" if str(value).startswith("Entrada") else None)
        elif kind == "error":
            self.write(str(value), "error")
        elif kind == "stopped":
            was_stopped_by_user = self.run is not None and self.run.is_stopping
            self.run = None
            self._set_running(False)
            if was_stopped_by_user or value == 0:
                self.write("Parado.")
            else:
                self.write(
                    "El envío se ha parado solo. Mira los mensajes de arriba para "
                    "saber por qué.",
                    "error",
                )


def sharp_on_windows() -> None:
    """
    Tells Windows that the window draws itself for the screen's scale, so the text is
    not blurry on high-resolution screens.
    """
    if sys.platform == "win32":
        with contextlib.suppress(Exception):
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)


def main() -> None:
    """
    Opens the window and waits until it is closed.
    """
    sharp_on_windows()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
