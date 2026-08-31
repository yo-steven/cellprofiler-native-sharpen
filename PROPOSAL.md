# Proposal. Steven Li → Simmons Lab

**August 24, 2026**

This is written to be forwarded. It assumes the reader is the person who actually knows
where the bottlenecks are, not someone who needs the project explained to them.

---

## 1. What I built

The paper states an intent to replace the ImageJ sharpening step with native CellProfiler
functionality. It's done, as a real repository, `cellprofiler-native-sharpen`.

- **A `Sharpen` plugin module** for CellProfiler 4.2.7, the version the protocol uses,
  dropped into the exact documented position in place of `RunImageJMacro`.
- **`cpsharpen patch`** rewrites your `.cppipe` with that one module swapped. Everything
  else in the file is byte-identical. Same module sequence, same object identities, same CSV
  columns in the same order, the existing Excel, Prism, and R imports keep working untouched.
- **`cpsharpen verify`**, the equivalence harness. Point it at a folder of your images and
  your pipeline. It runs both versions, pairs objects by centroid rather than by
  `ObjectNumber` (so CellProfiler renumbering doesn't register as a false difference), diffs
  every shared numeric column at a tolerance you set, and prints PASS or FAIL. Exit code 0 or
  1, so it drops into CI. The mesenchymal morphology score `1 / (FormFactor × Solidity)` gets
  its own line.
- **`cpsharpen selftest`** needs no CellProfiler, no Fiji, and no images, it checks the
  maths in about a second.
- **`cpsharpen doctor`** and **`cpsharpen install`** exist because the install failed
  silently on my own machine. CellProfiler scans one folder at startup and reports nothing
  when the path is wrong, so these reproduce its own discovery rules and name the one that
  fails.
- **`cpsharpen lint`** reads a pipeline as a graph of named images and objects and reports
  broken connections, silently shadowed names, dead steps, absolute paths, and undeclared
  plugins. The map of which settings are inputs and which are outputs is generated from
  CellProfiler's source rather than hand-written.
- **`cpsharpen scaffold`** generates the pipeline file your paper never deposited.
- 115 tests, BSD 3-Clause to match CellProfiler, pinned requirements, conda env and
  Dockerfile.

The harness is the actual deliverable. The module is the easy part.

## 2. What this proves, and what it does not

**The sharpening step itself is exact, not approximated.** ImageJ's `Process > Sharpen` is a
fixed 3×3 integer convolution; from `ij/process/ImageProcessor.java` the kernel is
`{-1,-1,-1, -1,12,-1, -1,-1,-1}`, normalised by the kernel sum of 4, with edge replication
and no output clamping on the float path, which is the path that runs, since CellProfiler
hands `RunImageJMacro` floating-point TIFFs. The native implementation is checked against a
line-by-line transliteration of that Java loop and comes back bit-identical, max difference
0.0, including the 1×1, 1×N and N×1 border cases.

I also checked whether a stock module already covers this rather than assuming it doesn't.
It doesn't, and the reasons are written down: `Smooth`'s circular average is a pillbox with
sub-pixel weights and a minimum radius above 1, `GaussianFilter` takes an integer sigma ≥ 1
where a 3×3 box is σ ≈ 0.816, `ImageMath` has no spatial kernel at all,
`EnhanceOrSuppressFeatures` is morphological and clips its negative response, and
`EnhanceEdges` never adds the high-pass back.

**What is not proven: end-to-end equivalence on your images.** I don't have them. Everything
above establishes that the operation is right; it does not establish that your specific
images, through your specific thresholding and object identification, produce identical
downstream measurements. That is exactly the gap `cpsharpen verify` exists to close, and it
is one command that you run, not one I run. `docs/REPORT.md` states what was verified from
the paper, what was inferred, what the public validation data does and does not establish,
and what still needs your images to settle.

## 3. This may already be done, and that's fine

I'm aware the pipeline work was largely finished last year and that the lab has moved back
to the biology. Two possibilities:

- **It's already done internally.** Then this cost you a forward and I'd like to know, so
  I stop guessing.
- **It's mostly done but not packaged, tested, or documented for outside use.** That is
  the common case, and it is the gap I'm actually filling, not capability, **capacity**.
  Your engineer can do this. He's doing other things. I'm not doing other things.

## 4. The part that isn't about ImageJ

Because "once that's done, is this it?" is the fair question:

**A. The pipeline file, which is already built.**
This is a *Methods and Protocols* paper, so its value is other labs reproducing it. But no
`.cppipe` was deposited with it, which means nobody outside the lab can run the protocol at
all. `cpsharpen scaffold` generates one from the published text, with every setting marked
as either stated in your paper (27 of them) or left at CellProfiler's own default (54, each
listed by name). Nothing is invented. Open it, correct the defaults that do not match what
you ran, and it is depositable. That costs you about fifteen minutes and gives your readers
the thing they currently cannot get.

**A2. A container around it.**
A pinned version of the full pipeline, raw images to CSV in one command, so a reader needs
neither a matching CellProfiler install nor Fiji at a hard-coded path. Zero change to how
you work internally.

**B. Standing regression check.**
The same harness, generalized: any time a module is tweaked or CellProfiler is upgraded,
one command tells you whether your measurements moved. Cheap to keep, valuable the one
time it matters.

**C. Construct consistency QC, a question, not an offer.**
The current focus is defining the constructs and improving the bioprinting. If print-to-print
consistency is something you currently eyeball, the imaging pipeline could close that
loop, spheroid size, shape, and count distributions compared across print batches, with
drift flagged automatically. I don't know your process well enough to claim this is useful.
I'd want to be told whether it is.

**D.** On the spreadsheet step. I understood that the automation is not a priority and I am
not proposing it. The standardization point stands on its own and is already handled by
keeping the schema stable.

## 5. What this costs the lab

A yes/no. Specifically:

- No meeting required to evaluate this.
- No setup on your end beyond the existing CellProfiler install.
- No images sent to me. The harness runs on your machine, on your data.
- No supervision time. I don't need to be managed to make progress.
- No funding, no position, no space in the lab.

If it's a no, that's genuinely useful information and I'll take it as such.

## 6. IP, publication, and paperwork

Raising this before anyone has to:

I understand that work with proprietary consideration doesn't get published, and that
entrepreneurial and academic incentives can pull in opposite directions. My position is
that this is your lab's call, not mine, and I'd rather have it settled in writing early
than discovered late.

- Anything built for the lab is the lab's to publish, withhold, license, or commercialize.
- I will sign an MOU, NDA, IP assignment, or authorship agreement in whatever form you
  normally use, before any further work.
- I have no interest in commercializing anything derived from this work, and I'm happy for
  that to be a written term rather than a verbal assurance.

The code currently in this repo is standalone, written from the published open-access
protocol, and touches nothing proprietary.

## 7. What I'd get out of it

Straightforwardly: the experience, and a first real research credential. I can't get into
computational or bio-adjacent research conversations without having done research, and
right now the honest answer to "have you done research?" is that I've shipped a lot of
engineering and no science. Working under someone with your record fixes that, and
authorship where it's earned would matter, but it isn't the condition.

The shorter version: this is worth my time even if it ends after one deliverable.

## 8. How I work, and what I don't have

**Don't have:** wet-lab experience, imaging background, or formal biology training. I'm not
going to pretend otherwise. Every engineer described in the meeting came into the biology
from the outside; I'd be doing the same, and I'd expect to be corrected often.

**Do have:** shipping software and hardware that has to run correctly on someone else's
machine, without me there. That is the entire nature of the harness in this repo, and it's
the same discipline as putting firmware in a car that isn't mine.

**How I operate:** remote, self-directed, fast. We spoke this afternoon; this existed by that evening. That's the pace, not a
one-time effort.

---

**Steven Li** · stevenli.tr@gmail.com · Toronto, ON

## 9. What I would propose committing

You said it plainly, and from experience rather than theory:

> "Everybody's very enthusiastic initially because it is something that we need
> or want to do. But we have miscalculated how important it is. Then over time,
> because it's like, oh, it's just for a paper..."

And separately, that you do not operate well on a project with no money behind
it, and that a new project usually has none yet.

An assurance from me is worth very little against that, so here are numbers
instead. These are a proposal rather than a declaration; tell me if the shape is
wrong and I will work to whatever suits you.

| | |
|---|---|
| Time | **20 hours a week**, roughly **1,000 hours** over the year |
| Response | **Inside 24 hours**, always |
| Output | Something in the repository **every second Friday**, **26** in a year |
| Terms | Unpaid |

Three notes on those.

**The response time is the one that matters most.** What you described was not
people working badly. It was people going quiet. That is the failure you can
detect fastest and the one I can rule out most cheaply.

**None of it depends on your funding.** I am not asking for money, a position,
or space, so whether this project has a budget changes nothing about whether I
finish it. That removes the specific mechanism by which the collaborations you
described came apart.

**Tell me early if it is not useful.** If the answer is "we already did this" or
"that is not the bottleneck," I would rather have it in one line than keep going
out of politeness. Nobody wanting to say a thing has stopped being worthwhile is
what makes it drift.

On leveraging it further: I have no plan to commercialise anything here and
would sign that as a term. If something with proprietary value did emerge, that
is your lab's call, and I would rather it were written down before it matters
than after.
