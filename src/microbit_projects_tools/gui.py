"""
Window of the weather station of microbit-projects: estacion-thingspeak.exe on Windows.

The user writes the channel number, the write API key and the seconds between uploads
and chooses where the data comes from, in one of three tabs: "Fichero" (a finished file
with one JSON object per line, picked with the mouse), "Log" (a file like that to which
another program is still adding lines) or "USB" (the port of the micro:bit). "Empezar a
enviar" starts the upload and "Parar" stops it; the messages at the bottom tell how it
goes.

The window does not upload anything itself: it runs the command line (cli.py) in
another process and shows what it writes, so what the window does is what the order
`estacion-thingspeak fichero ...`, `estacion-thingspeak log ...` or
`estacion-thingspeak usb ...` does. Only the
check of a data file, which has nothing to upload, is done here. The texts are in
Spanish: the users are children of about 11 who follow the instructions of
microbit-projects.
"""

import contextlib
import functools
import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import cast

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
    DataFileKind,
    UploadSettingsError,
    check_api_key,
    check_channel_id,
    check_file,
    check_interval,
    verify_data_file,
)

TITLE = "Estación meteorológica → ThingSpeak"
FILE_TYPES = [
    ("Ficheros de datos", "*.txt *.log *.json *.csv"),
    ("Todos los ficheros", "*.*"),
]
POLL_MS = 100
"""How often the window reads the lines of the order that is running."""

FILE_TAB = 0
LOG_TAB = 1
USB_TAB = 2
"""Positions of the tabs "Fichero", "Log" and "USB"."""

FILE_KIND_OF_TAB: dict[int, DataFileKind] = {FILE_TAB: "json_file", LOG_TAB: "json_log"}
"""The kind of data file that each tab that sends a file reads."""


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
        self.file_paths: dict[DataFileKind, tk.StringVar] = {
            file_kind: tk.StringVar() for file_kind in FILE_KIND_OF_TAB.values()
        }
        self.port = tk.StringVar()
        self.inputs: list[ttk.Entry | ttk.Checkbutton | ttk.Button | ttk.Combobox] = []

        self._build()
        self._refresh_ports()
        root.after(POLL_MS, self._poll)

    # --- Layout -----------------------------------------------------------------

    def _build(self) -> None:
        """
        Builds the whole window: the channel box, the tabs, the buttons and the log.
        """
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)

        self._build_channel_box(frame)
        self.tabs = ttk.Notebook(frame)
        self.tabs.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self._build_data_file_tab(
            "Fichero",
            "json_file",
            "Un fichero ya terminado, con una medida en cada línea. Lo envía entero y "
            "se para solo. Mientras lo envía, no se puede cambiar.",
        )
        self._build_data_file_tab(
            "Log",
            "json_log",
            "Un fichero en el que otro programa sigue apuntando medidas, una en cada "
            "línea. Al acabarlas, espera a que lleguen más, hasta que pulses Parar.",
        )
        self._build_usb_tab()
        self._build_buttons(frame)
        self._build_log(frame)

    def _build_channel_box(self, frame: ttk.Frame) -> None:
        """
        Builds the box with the number of the channel and the write key.
        """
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
        show_key_checkbutton = ttk.Checkbutton(
            channel_box,
            text="Ver",
            variable=self.show_key,
            command=self._show_or_hide_key,
        )
        show_key_checkbutton.grid(row=1, column=2, padx=(8, 0))
        self.inputs += [channel_entry, self.key_entry, show_key_checkbutton]

    def _build_buttons(self, frame: ttk.Frame) -> None:
        """
        Builds the buttons to start, to stop and to clear the messages.
        """
        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.start_button = ttk.Button(
            buttons, text="▶  Empezar a enviar", command=self.start
        )
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(
            buttons, text="■  Parar", command=self.stop, state="disabled"
        )
        self.stop_button.pack(side="left", padx=(8, 0))
        ttk.Button(
            buttons, text="Borrar mensajes", command=self._clear_messages_of_log
        ).pack(side="right")

    def _build_log(self, frame: ttk.Frame) -> None:
        """
        Builds the box of messages at the bottom of the window.
        """
        frame.rowconfigure(3, weight=1)
        self.log = ScrolledText(
            frame, height=12, wrap="word", state="disabled", font="TkDefaultFont"
        )
        self.log.grid(row=3, column=0, sticky="nsew")
        self.log.tag_configure("error", foreground="#b00020")
        self.log.tag_configure("ok", foreground="#1b5e20")

    def _build_data_file_tab(
        self, tab_title: str, file_kind: DataFileKind, explanation: str
    ) -> None:
        """
        Builds a tab to send a data file of the given kind.

        Args:
            tab_title: The text of the tab.
            file_kind: What the files of this tab hold.
            explanation: What the file of this tab looks like, for the user.
        """
        tab = ttk.Frame(self.tabs, padding=8)
        tab.columnconfigure(1, weight=1)
        self.tabs.add(tab, text=tab_title)
        interval_spinbox = self._build_interval_row(tab)
        choose_file_button = self._build_file_row(tab, file_kind)
        ttk.Label(tab, text=explanation, wraplength=560).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )
        self.inputs += [interval_spinbox, choose_file_button]

    def _build_interval_row(self, tab: ttk.Frame) -> ttk.Spinbox:
        """
        Builds the rows to choose the seconds between two uploads; returns the box.
        """
        ttk.Label(tab, text="Segundos entre envíos").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        interval_spinbox = ttk.Spinbox(
            tab,
            textvariable=self.interval,
            from_=MINIMUM_INTERVAL_S,
            to=3600,
            increment=5,
            width=8,
        )
        interval_spinbox.grid(row=0, column=1, sticky="w")
        ttk.Label(
            tab,
            text=f"{MINIMUM_INTERVAL_S:g} como mínimo: ThingSpeak tira los datos que "
            "llegan más deprisa.",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))
        return interval_spinbox

    def _build_file_row(self, tab: ttk.Frame, file_kind: DataFileKind) -> ttk.Button:
        """
        Builds the row to choose the data file of a kind; returns its button.
        """
        ttk.Label(tab, text="Fichero de datos").grid(
            row=2, column=0, sticky="w", padx=(0, 8)
        )
        ttk.Entry(tab, textvariable=self.file_paths[file_kind], state="readonly").grid(
            row=2, column=1, sticky="ew"
        )
        choose_file_button = ttk.Button(
            tab,
            text="Elegir fichero…",
            command=functools.partial(self._choose_file, file_kind),
        )
        choose_file_button.grid(row=2, column=2, padx=(8, 0))
        return choose_file_button

    def _build_usb_tab(self) -> None:
        """
        Builds the tab to send what the micro:bit writes to its USB port.
        """
        tab = ttk.Frame(self.tabs, padding=8)
        tab.columnconfigure(1, weight=1)
        self.tabs.add(tab, text="USB")

        ttk.Label(tab, text="Puerto de la micro:bit").grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        self.port_box = ttk.Combobox(tab, textvariable=self.port)
        self.port_box.grid(row=0, column=1, sticky="ew")
        search_ports_button = ttk.Button(
            tab, text="Buscar puertos", command=lambda: self._refresh_ports(True)
        )
        search_ports_button.grid(row=0, column=2, padx=(8, 0))
        ttk.Label(
            tab,
            text="Mira el cable cada segundo y sube la última línea que llega. Cierra "
            "MakeCode en el navegador, o se queda con el cable.",
            wraplength=560,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.inputs += [self.port_box, search_ports_button]

    def _show_or_hide_key(self) -> None:
        """
        Shows the write key if the box "Ver" is ticked, and hides it if not.
        """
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
        is_exactly_one_microbit = len(microbits) == 1
        has_several_microbits = len(microbits) > 1
        if is_exactly_one_microbit:
            self.port.set(microbits[0].label)
        if not announce:
            return
        if is_exactly_one_microbit:
            self.write(f"La micro:bit está en {microbits[0].device}.", "ok")
        elif has_several_microbits:
            self.write("Hay varias micro:bit enchufadas. Elige la tuya.", "error")
        else:
            self.write(
                "No veo la micro:bit. Comprueba que está enchufada con un cable de "
                "datos y vuelve a pulsar Buscar puertos.",
                "error",
            )

    def _choose_file(self, file_kind: DataFileKind) -> None:
        """
        Asks the user for the data file of a tab and checks it.

        Args:
            file_kind: What the files of the tab hold.
        """
        current_file_text = self.file_paths[file_kind].get()
        current_folder = (
            Path(current_file_text).parent if current_file_text else Path.cwd()
        )
        chosen_file_text = filedialog.askopenfilename(
            parent=self.root,
            title="Elige el fichero de datos",
            filetypes=FILE_TYPES,
            initialdir=current_folder,
        )
        if chosen_file_text:
            self.file_paths[file_kind].set(str(Path(chosen_file_text)))
            self._verify_file(file_kind)

    def _verify_file(self, file_kind: DataFileKind) -> None:
        """
        Checks the format of the chosen file of a tab and tells the result in the log.

        Args:
            file_kind: What the files of the tab hold.
        """
        file_path = Path(self.file_paths[file_kind].get())
        verification = verify_data_file(file_path, file_kind)
        if verification.is_valid:
            self.write(
                f"El fichero está bien: {verification.line_count} líneas con datos.",
                "ok",
            )
        for problem in verification.problems:
            self.write(f"Aviso: {problem}", "error")

    def _clear_messages_of_log(self) -> None:
        """
        Removes every message of the log.
        """
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def write(self, text: str, color_tag: str | None = None) -> None:
        """
        Adds a line to the log at the bottom of the window.

        Args:
            text: The line.
            color_tag: "ok" (green) or "error" (red); None for the normal color.
        """
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", (color_tag,) if color_tag else ())
        self.log.see("end")
        self.log.configure(state="disabled")

    # --- Upload -----------------------------------------------------------------

    def start(self) -> None:
        """
        Checks the settings and runs the order of the command line.
        """
        is_already_running = self.run is not None
        if is_already_running:
            return
        try:
            api_key = check_api_key(self.api_key.get())
            arguments = self._collect_arguments_of_order()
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

    def _collect_arguments_of_order(self) -> list[str]:
        """
        Returns the arguments of the order for the tab that is open, from what the user
        wrote in the window.

        Raises:
            UploadSettingsError: If something is missing or wrong.
        """
        channel_id = check_channel_id(self.channel_id.get())
        current_tab_index = self.tabs.index("current")
        is_data_file_tab_open = current_tab_index in FILE_KIND_OF_TAB
        if is_data_file_tab_open:
            file_kind = FILE_KIND_OF_TAB[current_tab_index]
            file_path = check_file(self.file_paths[file_kind].get())
            interval_s = check_interval(self.interval.get())
            return file_arguments(file_kind, channel_id, file_path, interval_s)
        port_name = device_name_of(self.port.get())
        is_port_name_missing = not port_name
        if is_port_name_missing:
            raise UploadSettingsError(
                "Elige el puerto de la micro:bit, por ejemplo COM3."
            )
        return usb_arguments(channel_id, port_name)

    def stop(self) -> None:
        """
        Stops the order; the buttons change once it has stopped.
        """
        is_running = self.run is not None
        if is_running:
            self.stop_button.configure(state="disabled")
            cast(CliRun, self.run).stop()

    def close(self) -> None:
        """
        Stops the order, if needed, and closes the window.
        """
        is_running = self.run is not None
        if is_running:
            cast(CliRun, self.run).stop()
        self.root.destroy()

    def _set_running(self, running: bool) -> None:
        """
        Enables or disables what the user can touch while the order runs.

        Args:
            running: True while the order runs: the inputs and the other tabs are
                disabled, and only Parar is enabled.
        """
        state_when_idle = "disabled" if running else "normal"
        state_when_running = "normal" if running else "disabled"
        for widget in self.inputs:
            widget.configure(state=state_when_idle)
        self._set_state_of_the_other_tabs(state_when_idle)
        self.start_button.configure(state=state_when_idle)
        self.stop_button.configure(state=state_when_running)

    def _set_state_of_the_other_tabs(self, tab_state: str) -> None:
        """
        Sets the state of every tab but the one that is open.

        Args:
            tab_state: "normal" or "disabled".
        """
        current_tab_index = self.tabs.index("current")
        for tab_index in range(self.tabs.index("end")):
            is_current_tab = tab_index == current_tab_index
            if not is_current_tab:
                self.tabs.tab(tab_index, state=tab_state)

    def _poll(self) -> None:
        """
        Shows the lines that the order wrote since the last time, and looks again soon.
        """
        while True:
            try:
                kind, value = self.lines.get_nowait()
            except queue.Empty:
                break
            self._handle_line_of_order(kind, value)
        self.root.after(POLL_MS, self._poll)

    def _handle_line_of_order(self, kind: str, value: str | int | None) -> None:
        """
        Shows a line of the order in the log, or ends the run if it has stopped.

        Args:
            kind: "out" or "error" with a line of text, "stopped" with the exit code.
            value: The line, or the exit code.
        """
        is_normal_line = kind == "out"
        is_error_line = kind == "error"
        is_stop_notice = kind == "stopped"
        if is_normal_line:
            self._show_normal_line(str(value))
        elif is_error_line:
            self.write(str(value), "error")
        elif is_stop_notice:
            self._finish_run(exit_code=value)

    def _show_normal_line(self, line_text: str) -> None:
        """
        Shows a line the order wrote, in green if it tells an update that was stored.
        """
        is_stored_update = line_text.startswith("Entrada")
        self.write(line_text, "ok" if is_stored_update else None)

    def _finish_run(self, exit_code: str | int | None) -> None:
        """
        Gives the window back to the user once the order has stopped.

        Args:
            exit_code: The exit code of the order; 0 if it ended well.
        """
        was_stopped_by_user = self.run is not None and self.run.is_stopping
        ended_well = exit_code == 0
        self.run = None
        self._set_running(False)
        is_stop_expected = was_stopped_by_user or ended_well
        if is_stop_expected:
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
    is_windows = sys.platform == "win32"
    if is_windows:
        with contextlib.suppress(Exception):
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]


def main() -> None:
    """
    Opens the window and waits until it is closed.
    """
    sharp_on_windows()
    root = tk.Tk()
    App(root)
    root.mainloop()


is_run_as_script = __name__ == "__main__"
if is_run_as_script:
    main()
