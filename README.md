# Inkfish Labs Sepia API

Reusable Python flowchart model with SVG and PNG rendering.

## About the name

Sepia is the name for a warm brown pigment and the color made with it. The
traditional pigment came from the ink of cuttlefish; *sepia* comes from the
Greek word for cuttlefish via Latin. A fitting name for an Inkfish Labs
project.

## Install

```powershell
python -m pip install Inkfish-Sepia
```

For development:

```powershell
python -m pip install -e ".[dev]"
```

## Python API

```python
from sepia import Flowchart

chart = Flowchart(title="Order processing")
chart.add_block("start", "start", "Start")
chart.add_block("check", "decision", "In stock?")
chart.add_block("ship", "process", "Ship order")
chart.add_block("end", "end", "End")

chart.connect("start", "check")
chart.connect("check", "ship", "Yes")
chart.connect("check", "end", "No")
chart.connect("ship", "end")

# Render in memory.
svg = chart.render_svg()
png = chart.render_png()

# Or export directly to a file.
chart.export("order-processing.svg")
chart.export("order-processing.png")

# Save and reload an editable chart as JSON.
chart.save("order-processing.json")
loaded_chart = Flowchart.load("order-processing.json")
```

`add_block(id, kind, text)` creates a block with a unique ID. Use that ID in
`connect(source, target, label="")` to connect blocks. The connection label is
optional.

### Block kinds

- `start` - the beginning of a flow.
- `end` - the end of a flow.
- `process` - an action or operation.
- `decision` - a branch or yes/no question.
- `input_output` - data entering or leaving the process.
- `document` - a document produced or used.
- `subprocess` - a reusable or separately defined process.
- `database` - stored data.
- `preparation` - initialization or setup.
- `connector` - a compact connection or junction point.

All block kinds can be rendered as SVG or PNG. Colors for each kind can be
customized as a two-color gradient:

```python
chart.set_colors("process", "#d1ebfa", "#a9d8f6")
```

## Tests

```powershell
python -m pytest
```

## Build for PyPI

```powershell
python -m build
python -m twine check --strict dist\*
```

Upload a release only after testing the wheel:

```powershell
python -m twine upload --repository testpypi dist\*
python -m twine upload dist\*
```
