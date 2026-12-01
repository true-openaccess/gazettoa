# A demo library

The small examples of toa have no symbols, no RNL drawings, no Monte Carlo records and no adapter.
These drafts of TOA 0.2 make a library that has them, for the preview and the tests of Gazettoa.
They lie flat, as TOA 6.2 recommends: each directory is a draft, named `<prefix>_draft-<tag>`.

- **Interfaces:** `inv` and `buf2`, each with a `symbol.rnl`; and `inv-alt`, the pins of `inv`
  under other names (`in`, `out`).
- **An adapter**, `inv/inv-alt` (type `adp`): the pins of `inv` and of `inv-alt`, one to one, so a
  testbench of one can measure a circuit of the other (TOA 17).
- **Circuits of `inv`,** of two transistors each: `cmos.g1`, drawn; `cmos.g2`, its next version
  (`base`), with a wider p-channel transistor; `cmos-x2.g1`, twice as wide, and `cmos-lp.g1`, with
  long channels, both naming `cmos.g1` in `references`, so each starts a series of its own
  (TOA 3.4). Each lists the device definition file `demo-devices.spice` it needs (TOA 13.1). One
  circuit of `buf2`, `two-inv.g1`, is made of two instances of `cmos.g1` (`uses`), drawn with the
  symbol of `inv`.
- **`cmos-copy.g1`**, in `later/`: the netlist of `cmos.g1` byte for byte, by another author,
  without `base` or `references`. `examples.py` publishes it a day after the others, and the site
  marks it: same files, lineage not declared (decision B35).
- **Testbenches:** `inv/char.g1` (delay and power, with the parameter `vdd` and the option `temp`
  and their defaults) and `buf2/delay.g1`, which observes the probe `stage1`, the output of the
  first inverter inside the buffer. Their netlists instantiate the block measured as `socket` and
  set none of their parameters or options (TOA 14).
- **A test plan,** `inv/char-plan.g1` (type `tpl`): the four circuits of `inv` at 1.8 V, `cmos.g1`
  at 1.2 V with looser requirements, and a Monte Carlo run of `cmos.g1`, each with what its delay
  and power must reach (TOA 15).
- **Evidence records,** in `evd/`, sealed after the objects they name, since a record names only
  objects (TOA 16.2): two records of `cmos.g1` at 1.8 V with the same inputs, whose power differs
  by more than its tolerance, so their group disagrees; one at 1.2 V; one of `cmos-x2.g1`, which
  misses its power requirement, and one of `cmos-lp.g1`; one of `two-inv.g1` that gives the probe
  `stage1` its net, `mid`, and was not run from a plan; and two Monte Carlo records (kind `mc`) of
  one sampling plan, samples 1 to 20 in one simulation and 11 to 20 each alone, with their
  `samples.csv`. The values of every record are made up.
- **A frozen library,** in `lib/`, `gaze-demo.g1` (type `lib`): every object of the first day, its
  members with the readable names and groups of its `lib.yaml` (TOA 19).

Drafts in `evd/`, `lib/` and `later/` name the objects they need as `$(<draft name>)`, which
`scripts/examples.py` replaces with the names those drafts were sealed as. It seals the drafts with
`toa seal`, tidies the library with `toa source --publish`, writes the readable names, groups and
latest marks into the library list as a maintainer does by hand (`cmos.g2`, not `cmos.g1`, is
marked; `cmos-copy.g1` is left unmarked), and commits, with fixed dates. The netlists were solved
once with `rnl solve`; their drawings are complete.

An object holds no model card (TOA 13.4, item 3): the types of the transistor models `nch` and
`pch`, which RNL needs to draw them, are given by `@DEVICE` in the header record of each netlist.
The testbenches include neither the circuit tested nor the models; assembling a run adds them
(TOA 7.6).

All files here are CC0-1.0, as every object says in its `license`.
