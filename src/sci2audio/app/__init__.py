"""Application: the jobs and their settings; wires the pipeline stages together.

`JobRunner.run_script` runs the script job (#70): a file in, the listening script and the
pre-analysis report out. `JobRunner.run_audio` runs the audio job (#71): a file in, the
audiobook out, resuming from the working folder's chunk cache; a job choosing more
chapters than the project has made adds them (#726). `JobRunner.run_book` builds the whole
audiobook as one M4B or MP3 from the chapters made, on request (#725). Each job gets its
`JobSettings` and working folder passed in; the settings file (`load_settings`,
`save_settings`) and the default folders are used only by the command line and the server,
which lay a job's choices over the saved settings with `job_settings`. The settings' record
forms are `saved_form`, `record_form` and `board_form`.
"""

from sci2audio.app.audio import (
    AudioJob,
    AudioPlan,
    AudioProgress,
    PlannedChunk,
    SkippedUtterance,
    kept_settings,
    kept_settings_or_own,
    plan_audio,
    run_audio_job,
)
from sci2audio.app.book import BookProgress, BuiltBook, MissingChaptersError, build_book
from sci2audio.app.chapters import (
    REFERENCE_NAMES,
    Chapter,
    default_selection,
    document_title,
    find_chapters,
    is_reference_title,
)
from sci2audio.app.chunks import chunk_key, clean_work_folder
from sci2audio.app.config import (
    default_config_file,
    default_models_folder,
    default_work_folder,
    file_id,
    load_settings,
    save_settings,
)
from sci2audio.app.job import (
    EXTRACTORS,
    JobBusyError,
    JobCancelledError,
    JobError,
    OutputExistsError,
    Phase,
    ScriptFiles,
    ScriptJob,
    SettingsChangedError,
    UnreadableFileError,
    UnreadableTextError,
    UnsupportedFileError,
    run_script_job,
    script_files,
)
from sci2audio.app.logs import own_warnings_only
from sci2audio.app.playable import (
    ChapterState,
    PlayableChapter,
    chapter_states,
    playable_chapters,
)
from sci2audio.app.report import (
    Report,
    build_report,
    encoding_warning,
    language_warning,
    report_data,
    report_markdown,
    script_text,
    shown_original,
)
from sci2audio.app.runner import JobRunner
from sci2audio.app.script import ChapterScript, ScriptResult, prepare_script, speakable
from sci2audio.app.settings import (
    EVERY_CHAPTER,
    JobSettings,
    board_form,
    job_settings,
    record_form,
    saved_form,
)
from sci2audio.app.voice import VoiceSource, kokoro_voice

__all__ = [
    "EVERY_CHAPTER",
    "EXTRACTORS",
    "REFERENCE_NAMES",
    "AudioJob",
    "AudioPlan",
    "AudioProgress",
    "BookProgress",
    "BuiltBook",
    "Chapter",
    "ChapterScript",
    "ChapterState",
    "JobBusyError",
    "JobCancelledError",
    "JobError",
    "JobRunner",
    "JobSettings",
    "MissingChaptersError",
    "OutputExistsError",
    "Phase",
    "PlannedChunk",
    "PlayableChapter",
    "Report",
    "ScriptFiles",
    "ScriptJob",
    "ScriptResult",
    "SettingsChangedError",
    "SkippedUtterance",
    "UnreadableFileError",
    "UnreadableTextError",
    "UnsupportedFileError",
    "VoiceSource",
    "board_form",
    "build_book",
    "build_report",
    "chapter_states",
    "chunk_key",
    "clean_work_folder",
    "default_config_file",
    "default_models_folder",
    "default_selection",
    "default_work_folder",
    "document_title",
    "encoding_warning",
    "file_id",
    "find_chapters",
    "is_reference_title",
    "job_settings",
    "kept_settings",
    "kept_settings_or_own",
    "kokoro_voice",
    "language_warning",
    "load_settings",
    "own_warnings_only",
    "plan_audio",
    "playable_chapters",
    "prepare_script",
    "record_form",
    "report_data",
    "report_markdown",
    "run_audio_job",
    "run_script_job",
    "save_settings",
    "saved_form",
    "script_files",
    "script_text",
    "shown_original",
    "speakable",
]
