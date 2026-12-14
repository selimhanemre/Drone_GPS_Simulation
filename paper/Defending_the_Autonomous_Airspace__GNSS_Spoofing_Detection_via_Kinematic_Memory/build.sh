#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if command -v latexmk >/dev/null 2>&1; then
    latexmk -pdf -interaction=nonstopmode -halt-on-error Example_2027.tex
else
    pdflatex -interaction=nonstopmode -halt-on-error Example_2027.tex
    pdflatex -interaction=nonstopmode -halt-on-error Example_2027.tex
    pdflatex -interaction=nonstopmode -halt-on-error Example_2027.tex
fi
