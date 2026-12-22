"""
Window of the weather station of microbit-projects: estacion-thingspeak.exe on Windows.

The user writes the write API key and the seconds between uploads, maps each field of
the ThingSpeak channel to a variable of the data file, picks the file with the mouse
and presses "Empezar a enviar". One line of the file is uploaded per interval; the log
at the bottom tells how it goes. The texts are in Spanish: the users are children of
about 11 who follow the instructions of microbit-projects.

The upload runs in its own thread, with its own asyncio loop, so the window keeps
responding; the thread talks to the window only through a queue.
"""

import asyncio
import contextlib
import logging
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any

from microbit_projects_tools import messages
from microbit_projects_tools.models.data import Data
from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.upload import (
    DEFAULT_INTERVAL_S,
    FIELD_NUMBERS,
    MINIMUM_INTERVAL_S,
    STATION_FIELDS,
    UPLOAD_TIME,
    UploadSettingsError,
    build_upload_pipeline,
    check_api_key,
    check_fields,
    check_file,
    check_interval,
    is_end_of_file,
)

TITLE = "Estación meteorológica → ThingSpeak"
SUGGESTED_NAMES = ["", UPLOAD_TIME, "temperatura", "presion", "humedad", "bateria"]
"""Offered in the list of each field; any other variable name can be written."""

FILE_TYPES = [
    ("Ficheros de datos", "*.json *.txt *.csv"),
    ("Todos los ficheros", "*.*"),
]
POLL_MS = 100
"""How often the window reads the messages of the upload thread."""

Message = tuple[str, Any]
"""(kind, value) put in the queue by the upload thread: kinds are entry, data, log and
stopped."""


class QueueHandler(logging.Handler):
    """
    Logging handler that puts the records in the queue of the window.
    """

    def __init__(self, messages_queue: "queue.Queue[Message]"):
        super().__init__(level=logging.WARNING)
        self.messages_queue = messages_queue

    def emit(self, record: logging.LogRecord) -> None:
        self.messages_queue.put(("log", record))


class Upload:
    """
    Runs a pipeline in a thread of its own until stop() is called.
    """

    def __init__(self, pipeline: DataPipeline, messages_queue: "queue.Queue[Message]"):
        self.messages_queue = messages_queue
        self._loop = asyncio.new_event_loop()
        self._task = self._loop.create_task(pipeline.run())
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        """
        Starts uploading.
        """
        self._thread.start()

    def stop(self) -> None:
        """
        Asks the upload to stop; the queue gets ("stopped", None) once it has.
        """
        with contextlib.suppress(RuntimeError):  # The loop has already closed.
            self._loop.call_soon_threadsafe(self._task.cancel)

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception:
            logging.getLogger(__name__).exception("The upload stopped")
        finally:
            self._loop.close()
            self.messages_queue.put(("stopped", None))


class App:
    """
    The window.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.messages_queue: queue.Queue[Message] = queue.Queue()
        self.upload: Upload | None = None
        self.fields: dict[int, str] = {}
        self.waiting_for_lines = False

        root.title(TITLE)
        root.minsize(560, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.api_key = tk.StringVar()
        self.show_key = tk.BooleanVar(value=False)
        self.interval = tk.StringVar(value=f"{DEFAULT_INTERVAL_S:g}")
        self.file_path = tk.StringVar()
        self.field_names = {
            number: tk.StringVar(value=STATION_FIELDS.get(number, ""))
            for number in FIELD_NUMBERS
        }
        self.inputs: list[ttk.Entry | ttk.Checkbutton | ttk.Button] = []

        self._build()
        logging.getLogger().addHandler(QueueHandler(self.messages_queue))
        logging.getLogger().setLevel(logging.WARNING)
        root.after(POLL_MS, self._poll)

    # --- Layout -----------------------------------------------------------------

    def _build(self) -> None:
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)

        key_box = ttk.LabelFrame(
            frame, text="1. Clave de escritura (Write API Key)", padding=8
        )
        key_box.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        key_box.columnconfigure(0, weight=1)
        self.key_entry = ttk.Entry(key_box, textvariable=self.api_key, show="•")
        self.key_entry.grid(row=0, column=0, sticky="ew")
        show = ttk.Checkbutton(
            key_box, text="Ver", variable=self.show_key, command=self._toggle_key
        )
        show.grid(row=0, column=1, padx=(8, 0))
        self.inputs += [self.key_entry, show]

        interval_box = ttk.LabelFrame(frame, text="2. Segundos entre envíos", padding=8)
        interval_box.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        spinbox = ttk.Spinbox(
            interval_box,
            textvariable=self.interval,
            from_=MINIMUM_INTERVAL_S,
            to=3600,
            increment=5,
            width=8,
        )
        spinbox.grid(row=0, column=0)
        ttk.Label(
            interval_box,
            text=f"{MINIMUM_INTERVAL_S:g} como mínimo: ThingSpeak tira los datos "
            "que llegan más deprisa.",
        ).grid(row=0, column=1, padx=(8, 0), sticky="w")
        self.inputs.append(spinbox)

        fields_box = ttk.LabelFrame(
            frame, text="3. Qué variable va en cada campo del canal", padding=8
        )
        fields_box.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        fields_box.columnconfigure(1, weight=1)
        ttk.Label(
            fields_box,
            text="Escribe el nombre de la variable, como en el fichero. Deja vacíos "
            f"los campos que no uses. {UPLOAD_TIME} es el momento del envío.",
            wraplength=700,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        for number, name in self.field_names.items():
            ttk.Label(fields_box, text=f"Field {number}").grid(
                row=number, column=0, sticky="w", padx=(0, 8), pady=1
            )
            combobox = ttk.Combobox(
                fields_box, textvariable=name, values=SUGGESTED_NAMES
            )
            combobox.grid(row=number, column=1, sticky="ew", pady=1)
            self.inputs.append(combobox)

        file_box = ttk.LabelFrame(frame, text="4. Fichero de datos", padding=8)
        file_box.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        file_box.columnconfigure(0, weight=1)
        ttk.Entry(file_box, textvariable=self.file_path, state="readonly").grid(
            row=0, column=0, sticky="ew"
        )
        choose = ttk.Button(file_box, text="Elegir fichero…", command=self._choose_file)
        choose.grid(row=0, column=1, padx=(8, 0))
        self.inputs.append(choose)

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, sticky="ew", pady=(0, 8))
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

        frame.rowconfigure(5, weight=1)
        self.log = ScrolledText(
            frame, height=10, wrap="word", state="disabled", font="TkDefaultFont"
        )
        self.log.grid(row=5, column=0, sticky="nsew")
        self.log.tag_configure("error", foreground="#b00020")
        self.log.tag_configure("ok", foreground="#1b5e20")

    def _toggle_key(self) -> None:
        self.key_entry.configure(show="" if self.show_key.get() else "•")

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
        Checks the settings and starts uploading.
        """
        if self.upload is not None:
            return
        try:
            api_key = check_api_key(self.api_key.get())
            interval_s = check_interval(self.interval.get())
            fields = check_fields(
                {number: name.get() for number, name in self.field_names.items()}
            )
            file_path = check_file(self.file_path.get())
            pipeline = build_upload_pipeline(
                api_key=api_key,
                file_path=file_path,
                fields=fields,
                interval_s=interval_s,
                on_entry=lambda entry, sent: self.messages_queue.put(
                    ("entry", (entry, sent))
                ),
                on_data=lambda data: self.messages_queue.put(("data", data)),
            )
        except UploadSettingsError as error:
            messagebox.showerror("Falta algo", str(error), parent=self.root)
            return

        self.fields = fields
        self.waiting_for_lines = False
        self.upload = Upload(pipeline, self.messages_queue)
        self._set_running(True)
        self.write(
            f"Envío {file_path.name}: una línea cada {interval_s:g} segundos. "
            "La primera sale ya."
        )
        self.upload.start()

    def stop(self) -> None:
        """
        Stops uploading; the buttons change once the upload has stopped.
        """
        if self.upload is not None:
            self.stop_button.configure(state="disabled")
            self.upload.stop()

    def close(self) -> None:
        """
        Stops uploading, if needed, and closes the window.
        """
        if self.upload is not None:
            self.upload.stop()
        self.root.destroy()

    def _set_running(self, running: bool) -> None:
        for widget in self.inputs:
            widget.configure(state="disabled" if running else "normal")
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def _poll(self) -> None:
        while True:
            try:
                kind, value = self.messages_queue.get_nowait()
            except queue.Empty:
                break
            self._handle(kind, value)
        self.root.after(POLL_MS, self._poll)

    def _handle(self, kind: str, value: Any) -> None:
        if kind == "entry":
            entry, sent = value
            self.write(messages.describe_entry(entry, sent, self.fields), "ok")
        elif kind == "data":
            self._handle_data(value)
        elif kind == "log":
            text = messages.describe_record(value)
            if text:
                self.write(text, "error")
        elif kind == "stopped":
            self.upload = None
            self._set_running(False)
            self.write("Parado.")

    def _handle_data(self, data: list[Data]) -> None:
        for text in messages.describe_data_errors(data):
            self.write(text, "error")
        if is_end_of_file(data):
            if not self.waiting_for_lines:
                self.write(
                    "No quedan líneas por enviar. Si el fichero crece, envío también "
                    "las nuevas. Pulsa Parar para terminar."
                )
            self.waiting_for_lines = True
        else:
            self.waiting_for_lines = False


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
