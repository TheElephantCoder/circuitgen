---
title: Python
description: Use CircuitGen in Python scripts.
---

import useBaseUrl from '@docusaurus/useBaseUrl';

# Python

<div className="docs-tldr"><strong>TL;DR</strong><p>Use <code>from_netlist()</code> to save a schematic from a netlist, or <code>generate()</code> to create one from a description using an AI provider. Use <code>validate()</code> to check a netlist and <code>render()</code> when you need image content without saving a file.</p></div>

The offline examples below use this small LED circuit. Download it as `led.json`:

<a className="docs-download" href={useBaseUrl('/examples/led.json')} download="led.json"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v8m0 0 3-3m-3 3L5 7M3 12v2h10v-2" /></svg> Download led.json</a>

Load the file once at the start of your script:

```python
import json
from pathlib import Path

netlist = json.loads(Path("led.json").read_text(encoding="utf-8"))
```

## Check a netlist with `validate()`

Call `validate()` when you want to find missing components, invalid pins, or other connection errors before drawing anything. It takes a netlist dictionary and does not create a file.

```python
from circuitgen import validate

check = validate(netlist)
if check.valid:
    print("Netlist is valid")
else:
    print(check.errors)
```

The returned `ValidationResult` has `valid` and `errors` fields. Its `electrical_report` shows the electrical checks that ran. Validation does not simulate the circuit or guarantee electrical safety.

## Generate schematics from netlists with `from_netlist()`

Use `from_netlist()` when you already have a netlist and want a saved schematic plus access to its connections and SVG. It validates and renders the netlist without an API key or internet access.

```python
from circuitgen import from_netlist

result = from_netlist(netlist, output="led.svg")
print(result.output_path)
```

If you omit `output`, it saves **`circuit.svg` in the current working directory**. SVG is the default format. A `.png` or `.pdf` filename selects that format; you can also set `output_format="png"` or `output_format="pdf"` explicitly. The input dictionary is left unchanged.

<div className="docs-schematic">
  <img className="docs-schematic--dark" src={useBaseUrl('/img/led-dark.svg')} alt="Rendered LED circuit" />
  <img className="docs-schematic--light" src={useBaseUrl('/img/led-light.svg')} alt="Rendered LED circuit" />
</div>

## Generate schematics from descriptions with `generate()`

Use `generate()` when you want to describe a circuit in words. The provider creates a netlist; CircuitGen checks it, renders it, and saves the schematic. This needs network access and an API key for your chosen provider.

### Set up your key

For example, with Gemini, set `GEMINI_API_KEY` in the terminal before running your Python script. Replace the placeholder with your own key:

```sh
# macOS or Linux
export GEMINI_API_KEY="YOUR_API_KEY"
```

```powershell
# PowerShell
$env:GEMINI_API_KEY = "YOUR_API_KEY"
```

Other providers use their own environment variable names, listed on the [AI Providers](./providers.md) page. If you saved a key through the interactive CLI's Settings, Python can also read it from the system's secure credential store. An environment variable takes priority over a stored key. Public `generate()` has no `api_key` parameter; keep keys out of source files.

### Choose a provider and model

Pass both `provider` and `model` when you want a specific combination. The model ID must be available to your key:

```python
from circuitgen import generate

result = generate(
    "A 9 V battery powering a red LED through a 360 Ω resistor.",
    provider="gemini",
    model="YOUR_MODEL_ID",
    output="generated.svg",
)
print(result.output_path)
```

Replace `YOUR_MODEL_ID` with a model your account can use. If you omit `provider`, Python uses Gemini. If you omit `model`, it uses the built-in default for the selected provider, which may differ from a model saved in CLI Settings.

Like `from_netlist()`, `generate()` saves **`circuit.svg` in the current working directory** when `output` is omitted. The output filename or `output_format` selects SVG, PNG, or PDF. Its request timeout defaults to **120 seconds**; `retry_transient`, `allow_model_fallback`, and `clarify` are off by default. Review generated values and connections before using a design.

## Work with `CircuitResult`

`generate()` and `from_netlist()` both return a `CircuitResult`. You can use it after saving a file or keep it for another export.

| Attribute | What it contains |
| --- | --- |
| `svg` | The schematic as SVG text, even when you saved a PNG or PDF. |
| `netlist` | The netlist with recognized component values normalized. |
| `model` | The parsed circuit model and its connections. |
| `output_path` | The saved file's path, or `None` when no file was saved. |
| `output_format` | The selected format: `svg`, `png`, or `pdf`. |
| `electrical_report` | The electrical checks performed on the circuit. |

For another file format, call `save()` with a filename. `encode()` gives you the content directly: SVG as text, or PNG/PDF as bytes.

```python
result.save("led.pdf")
pdf_bytes = result.encode("pdf")
```

To avoid writing the initial file, pass `output=None` to `generate()` or `from_netlist()`. You can save the returned result later. If `from_netlist()` cannot render an input, it raises `NetlistRenderError`; its `netlist` attribute keeps the supplied input.

## Render schematics in memory with `render()`

Use `render()` when you only need the finished image content, without a file or a `CircuitResult`. It accepts a netlist dictionary or a validated `CircuitModel`.

```python
from circuitgen import render

svg_text = render(netlist)                        # SVG text by default
png_bytes = render(netlist, output_format="png")  # Image bytes
```

`render()` also supports PDF bytes. For appearance changes, pass a `SchematicStyle`; `optimize=True` enables optional layout optimization. See [Customization](./customization.md) for styling and the [API Reference](/api) for the full parameter list.
