# Pipelines

**This folder deliberately does not ship a reconstructed copy of the paper's
`.cppipe`.**

The source paper (Amartey et al. 2026, doi:10.3390/mps9010021) states that its
raw data is "available by the authors on request" and deposits no pipeline
file, no macro and no images. It names the modules and roughly a dozen
parameter values; a CellProfiler pipeline of this shape serialises well over a
hundred setting lines. Writing the other ninety from prose would produce a file
that *looks* authoritative and is, in most of its settings, a guess.

So `cpsharpen` works the other way round: it takes **your** pipeline and
patches it.

```
cpsharpen patch --pipeline spheroid_analysis.cppipe
```

This finds the single `RunImageJMacro` block, replaces it with a `Sharpen`
block wired to the same input and output image names, and copies every other
byte of the file unchanged. That is what makes the equivalence claim
meaningful: the two pipelines differ in exactly one module, and you can `diff`
them to confirm it.

`macros/sharpen.ijm` is the reference macro for the *original* side of the
comparison, for anyone who needs to reconstruct it. See `docs/REPORT.md`.
