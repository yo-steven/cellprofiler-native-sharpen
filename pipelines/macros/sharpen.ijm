// Reference macro for the ORIGINAL, ImageJ-dependent pipeline.
//
// This is the macro that `RunImageJMacro` invokes in the published pipeline as
// this project reconstructs it. It is provided so that `cpsharpen verify` has
// a defined "before" side to compare against, and so anyone reproducing the
// paper without the authors' own macro has something concrete to start from.
//
// It is NOT taken from the paper -- the paper states that the step sharpens the
// image but does not print the macro text. See docs/REPORT.md, item I1.
//
// RunImageJMacro passes script parameters as `Directory='<tempdir>'`, and
// expects the macro to read the filename set in "What should this image
// temporarily saved as?" and write the filename set in "What is the image
// filename CellProfiler should load?".

#@ String Directory

open(Directory + File.separator + "input.tiff");
run("Sharpen");
saveAs("Tiff", Directory + File.separator + "output.tiff");
close();
