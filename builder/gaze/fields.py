"""Every type name and field name of TOA that Gazettoa reads, in one place: the manifests, the type
files, and the keys of the index of `toa` (index-format.md, format 4).

The names follow TOA 0.2 (`toa/spec/0.2/` in the toa repository): the manifest of 3.2.1, the same
for every type, and the type files of chapters 12 to 19. A rename is made here and nowhere else.
The builder turns manifests and type files into views with Gazettoa's own keys, so the pages never
read a field of TOA by name.
"""

# The types of TOA 0.2 (chapter 9): the prefix is the name of the type, and Gazettoa keys its
# pages, its data and its addresses by it. In the order pages list them.
TYPES = ("ifc", "ckt", "tbn", "tpl", "evd", "adp", "doc", "lib")


def kind_of(name: str) -> str:
    """The type of an object: the prefix of its name (TOA 2.1)."""
    return str(name).split("_", 1)[0]


# The manifest (TOA 3.2.1): ten fields, the same for every type.
TOA = "toa"
TYPE = "type"
TITLE = "title"
DESCRIPTION = "description"
TAGS = "tags"
AUTHOR = "author"
LICENSE = "license"
BASE = "base"
DEPENDENCIES = "dependencies"
REFERENCES = "references"

README = "README.md"


class REL:
    """The columns of `dependencies` and `references`, and the keys of their items (TOA 3.3.1)."""
    TOA = "toa"                 # objects: a name, or {object, note}
    FILE = "file"               # files outside the object: a name, or {file, match, sha256, note}
    OBJECT = "object"
    NOTE = "note"
    MATCH = "match"
    SHA256 = "sha256"


def type_file(prefix: str) -> str:
    """The type file of a type (TOA 3.5): `<prefix>.yaml`; a document has none."""
    return f"{prefix}.yaml"


class HISTORY:
    """`history.json` (TOA 3.4), as the index gives it under `history`."""
    FILE = "history.json"
    LISTED = "listed"           # the names of history.json, nearest ancestor first
    VERIFIED = "verified"
    GENERATION = "generation"   # the length of listed plus one


class INDEX:
    """Keys of the index of `toa` (index-format.md, format 4, sections 4 and 5)."""
    FORMAT = "toa-index"
    # the files of an object: `path`, `size`, `blob` (git's id) and `sha256`, which is null for a
    # library read by its address, whose objects the index reads only the small files of (8.3)
    FILES = "files"
    TYPE_FILE = "type_file"     # the type file, as JSON; null when there is none or it cannot be read
    FIRST_SEEN = "first_seen"   # when the index first saw the object, a place or a removal record
    BASE = "base"               # the object's `base`, as a list of at most one name
    BASE_BY = "base_by"         # who names this object in `base`, verified (8.3)
    HISTORY = "history"
    REFERENCES = "references"   # every object of dependencies.toa and references.toa: {name, at, kind}
    REF_KIND = "kind"           # dependency, reference
    DEPENDED_BY = "depended_by"     # {name, at}: who lists it in dependencies.toa
    REFERENCED_BY = "referenced_by"  # {name, at}: who lists it in references.toa
    LOCATIONS = "locations"
    LABEL = "label"             # on a place: the readable name its library's list gives (5.1, 6.2)
    LATEST = "latest"           # on a place: the library list marks it latest (5.2)
    NOTES = "notes"             # on a place: {file, size, text}
    # on a place: the timestamp proofs in <object name>.stamps/ beside it (4.3), each with `file` (its
    # path in the directory, which may hold `/`), `kind` (opentimestamps, rfc3161, other: only a hint
    # from the extension) and `size`; not checked by the index. TOA does not say what it holds.
    STAMPS = "stamps"
    STAMPS_DIR = ".stamps"      # the suffix of the stamps directory beside an object (4.3)
    REMOVALS = "removals"
    # on a removal record: its history, base and license are those of the object itself, or of a
    # record confirmed in an earlier run; only then is it a verified link of a lineage (8.3)
    CONFIRMED = "confirmed"
    NEWER = "newer"             # the newer versions of 7.5, from the latest marks
    MARKED_BY = "marked_by"     # in an item of `newer`: the libraries that mark it latest
    TOGETHER = "together"       # in an item of `newer`: the libraries that hold both
    DEPS_CHANGED = "dependencies_changed"   # in an item of `newer`: whether its dependencies differ (bool or None)
    # on an object: the same files without a declared lineage (8.3), computed by the index:
    # `earlier`, `later` (with `basis` library or dates, by first_seen), `common`; in index.json,
    # the numbers it used
    SAME_FILES = "same_files"
    GONE = "gone"               # on a library: objects here last time and not now, {name, removal}


class IFC:
    """`ifc.yaml` (TOA 12.2)."""
    MODULE = "module"
    PINS = "pins"
    SYMBOL_FILE = "symbol.rnl"


class PIN:
    NAME = "name"
    KIND = "kind"
    DIRECTION = "direction"
    WIDTH = "width"
    DESCRIPTION = "description"


class CKT:
    """`ckt.yaml` (TOA 13.2)."""
    IFC = "ifc"
    SUBCKT = "subckt"
    FORM = "form"
    FILES = "files"
    NETLIST = "netlist"         # the key of `files`, for circuits and testbenches alike
    USES = "uses"               # subcircuit name -> the circuit that defines it
    PROCESS = "process"         # for display only


class TBN:
    """`tbn.yaml` (TOA 14.2)."""
    IFC = "ifc"
    SOCKET = "socket"           # the subcircuit its netlist uses for the block measured
    PROBES = "probes"           # [{name, description}]: nodes inside the block measured
    FILES = "files"
    ANALYZE = "analyze"
    METRICS = "metrics"
    PARAMETERS = "parameters"   # name -> {unit, description, default}
    OPTIONS = "options"         # name -> {description, default}
    SIMULATORS = "simulators"   # [{name, version, flags}]


class PROBE:
    NAME = "name"
    DESCRIPTION = "description"


class ANALYZE:
    ENTRY = "entry"
    PYTHON = "python"
    PACKAGES = "packages"
    RESULTS = "results"         # the format of the results the script reads: psfascii, nutascii


class METRIC:
    ID = "id"
    UNIT = "unit"
    BETTER = "better"
    TOLERANCE = "tolerance"
    TOLERANCE_ABS = "abs"
    TOLERANCE_REL = "rel"
    DESCRIPTION = "description"


class PARAM:
    """An item of the `parameters` or `options` of a testbench."""
    UNIT = "unit"
    DESCRIPTION = "description"
    DEFAULT = "default"


class SIM:
    NAME = "name"
    VERSION = "version"
    FLAGS = "flags"


class TPL:
    """`tpl.yaml` (TOA 15.2): named configs, and the tests made of them."""
    CONFIGS = "configs"
    TESTS = "tests"
    # the keys a config may write, which are also the keys of a combined test
    TBN = "tbn"
    DUT = "dut"
    ADP = "adp"
    PROBES = "probes"
    MODELS = "models"
    OPTIONS = "options"
    PARAMETERS = "parameters"
    STATISTICS = "statistics"
    REQUIREMENTS = "requirements"   # metric id -> {min, max}


class REQ:
    MIN = "min"
    MAX = "max"


class EVD:
    """`evd.yaml` (TOA 16.2, 16.3)."""
    KIND = "kind"
    SIM = "sim"                 # a simulation
    MC = "mc"                   # a Monte Carlo simulation: statistics over samples
    KINDS = (SIM, MC)           # the kinds of 0.2
    DUT = "dut"
    TBN = "tbn"
    ADP = "adp"
    TEST = "test"               # the test of the test plan in references.toa that was run
    CONDITIONS = "conditions"
    PROBES = "probes"           # probe name -> the net of the circuit tested, in this run
    ENVIRONMENT = "environment"
    METRICS = "metrics"         # metric id -> a number, or for mc {n, failed, mean, sigma, min, max}
    EVIDENCE = "evidence"       # [{path, format, label}]
    SAMPLES_FILE = "evidence/samples.csv"   # of a record of the kind mc: one line per sample


class EVIDENCE:
    PATH = "path"
    FORMAT = "format"
    LABEL = "label"


class COND:
    """The slots of `conditions` (TOA 16.2)."""
    PARAMETERS = "parameters"
    OPTIONS = "options"
    MODELS = "models"
    SLOTS = (PARAMETERS, OPTIONS, MODELS)
    STATISTICS = "statistics"   # the fourth slot, of a Monte Carlo simulation only (16.3)
    MODEL_FILE = "file"         # the file name of an item of `models`
    MODEL_SECTION = "section"


class STAT:
    """`statistics`, the fourth slot of the conditions of a Monte Carlo simulation (TOA 16.3)."""
    METHOD = "method"           # mismatch, process, both
    SAMPLING = "sampling"       # random, lds, lhs
    POINTS = "points"           # the number of samples of the plan
    SEED = "seed"
    FIRST = "first"             # the first sample of this run; 1 when not written
    LAST = "last"               # the last sample of this run; points when not written
    MODE = "mode"               # each, batch
    # what may differ between two records of the same inputs (16.4): the range of the run, and how
    OF_THE_RUN = (FIRST, LAST, MODE)


class MCSTAT:
    """The statistics of one metric of a record of the kind mc (TOA 16.3)."""
    N = "n"
    FAILED = "failed"
    MEAN = "mean"
    SIGMA = "sigma"
    MIN = "min"
    MAX = "max"
    ALL = (N, FAILED, MEAN, SIGMA, MIN, MAX)


class ENV:
    SIMULATOR = "simulator"
    NAME = "name"               # of `simulator`
    VERSION = "version"         # of `simulator`
    COMMAND = "command"         # of `simulator`: the whole command line


class ADP:
    """`adp.yaml` (TOA 17.2)."""
    KIND = "kind"
    IFC_KIND = "ifc"            # the one kind of 0.2: between two interfaces
    IFC = "ifc"                 # [A, B]
    PINS = "pins"               # "same", or pin of A -> pin of B
    SAME = "same"


class LIB:
    """`lib.yaml` (TOA 19.2): the readable names and groups of the members."""
    MEMBERS = "members"
    LABEL = "label"
    GROUP = "group"


class REMOVAL:
    """The fields of a removal record (TOA 4.2) that the pages show."""
    LABEL = "label"
    REASON = "reason"
    COMMIT = "commit"
