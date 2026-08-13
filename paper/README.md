# Swift Build Bench paper

This directory contains the manuscript source for the Swift Build Bench
study. Its organization follows the arXiv LaTeX source layout used by the
reference manuscript: `main.tex` is the entry point, section files live under
`sections/`, and the BibTeX database is `references.bib`.

The manuscript is a draft until the preregistered dataset is frozen. Red
`TODO` markers identify claims, references, release links, and tables that
must be completed from verified evidence; no results should be filled in from
the pilot run by inference.

With a TeX installation, build in the ignored `paper/build/` directory:

```sh
mkdir -p paper/build
cd paper
pdflatex -interaction=nonstopmode -output-directory=build main.tex
bibtex build/main
pdflatex -interaction=nonstopmode -output-directory=build main.tex
pdflatex -interaction=nonstopmode -output-directory=build main.tex
```

Before an arXiv upload, inspect the generated PDF, remove intermediate files
from the submission archive, and include the `.tex`, `.bib`, and figure files
needed to compile `main.tex` from the source root.
