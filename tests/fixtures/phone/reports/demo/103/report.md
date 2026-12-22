# 103 — Export the notes as PDF

You can now export any note as a PDF from its page.

## What changed
- A new **Export** button on the note page, key `e`.
- Long code lines wrap instead of running off the page.
  - Pictures keep their size.
1. The file name is the note's title.

## See it
![The button on the note page](1.png)
![The exported PDF](2.png)
![Export with the key](demo.mp4)
![A picture that was never made](3.png)

## Not checked
Notes with more than 200 pages. A path like ![this](../../secret.png) or a web ![picture](https://example.com/x.png) stays text.

## Needs from you
Nothing.

## Details
| Check | Result | Time |
|---|---|---|
| `uv run pytest` | **212 passed** | 41 s |
| `uv run ruff check` | clean | 1 s |

```
$ notes export "Week 12" --format pdf --output ~/Documents/week-12.pdf
wrote 3 pages
```
