"""The documentation is part of the product: its config blocks must load, every product must be described, and the merge
cookbook's snippet must run as written."""
import re
from pathlib import Path

import yaml

from free_underway_data.config import PRODUCT_NAMES, load_config

ROOT = Path(__file__).resolve().parent.parent


def yaml_blocks(path):
    text = (ROOT / path).read_text()
    return [b for b in re.findall(r"```yaml\n(.*?)```", text, re.S)]


def test_every_product_is_described_in_products_md():
    text = (ROOT / "docs/products.md").read_text()
    for name in PRODUCT_NAMES:
        assert f"`{name}`" in text, name


def test_every_config_block_in_the_docs_loads():
    n = 0
    for doc in ("README.md", "docs/quickstart.md", "docs/adapters.md"):
        for block in yaml_blocks(doc):
            if "voyage:" in block and "products:" in block:
                load_config(yaml.safe_load(block))
                n += 1
    assert n >= 3


def test_the_example_configs_load():
    for p in ("examples/fake_ship/config.yaml", "examples/ship_with_openvdm.yaml"):
        load_config(str(ROOT / p))


def test_the_merge_cookbook_snippet_runs(tmp_path):
    text = (ROOT / "docs/merge-cookbook.md").read_text()
    code = re.search(r"<!-- test:pandas -->\n```python\n(.*?)```", text, re.S).group(1)
    exec(compile(code, "merge-cookbook", "exec"), {"__name__": "cookbook"})
