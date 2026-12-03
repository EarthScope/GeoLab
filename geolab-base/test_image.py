"""Smoke tests for ``geolab-base``: the pytest version of test_notebook.ipynb.

For every package in environment.yml (conda + pip): try to import it and
exercise one minimal API call. CLI-only packages get a which/--version
check instead. A failure here means something installed but doesn't load,
which is usually a sign of an ABI mismatch or a missing system library.

Run it inside the built image:

    pytest test_image.py

In CI, add ``--junitxml=smoke-tests.xml`` for GitLab's "Tests" tab, and
``-o junit_logging=system-out`` to include each package's version there.

Keep this in step with test_notebook.ipynb: a package added to one
should be added to the other.
"""

import importlib
import json
import os
import shutil
import subprocess
from importlib.metadata import version as installed_version
from pathlib import Path

import pytest


# ── Python packages ──────────────────────────────────────────────
# (module to import, label, optional smoke(mod) call)

def _s3fs_smoke(m):
    # environment.yml pins s3fs>=2026.9.0; the lock used to resolve 0.4.2.
    from packaging.version import Version
    assert Version(m.__version__) >= Version('2026.9.0'), f's3fs {m.__version__} is older than 2026.9.0'
    return m.S3FileSystem


def _matplotlib_smoke(m):
    m.use('Agg')  # no display in CI
    return m.figure.Figure()


PY_CHECKS = [
    # Cloud & storage
    ('awswrangler', None, None),
    ('boto3', None, lambda m: m.client('s3', region_name='us-east-1')),
    ('fsspec', None, lambda m: m.filesystem('memory')),
    ('obstore', None, None),
    ('s3fs', None, _s3fs_smoke),

    # Geospatial
    ('cartopy.crs', 'cartopy', lambda m: m.PlateCarree()),
    ('contextily', None, None),
    ('fiona', None, lambda m: m.supported_drivers),
    ('folium', None, lambda m: m.Map(location=[0, 0], zoom_start=2)),
    ('osgeo.gdal', 'gdal', lambda m: m.VersionInfo('RELEASE_NAME')),
    ('ipyleaflet', None, lambda m: m.Map()),
    ('lonboard', None, None),
    ('pyproj', None, lambda m: m.CRS('EPSG:4326')),
    ('shapely.geometry', 'shapely', lambda m: m.Point(0, 0).buffer(1).area),

    # Core scientific stack
    ('numpy', None, lambda m: int(m.array([1, 2, 3]).sum())),
    ('numba', None, lambda m: m.njit(lambda x: x + 1)(1)),
    ('scipy.stats', 'scipy', lambda m: m.norm.cdf(0)),
    ('pandas', None, lambda m: m.DataFrame({'a': [1, 2]}).shape),
    ('geopandas', None, None),
    ('matplotlib', 'matplotlib-base', _matplotlib_smoke),
    ('pygraphviz', None, lambda m: m.AGraph().add_node(1)),
    ('xarray', None, lambda m: m.DataArray([1, 2, 3]).sum().item()),
    ('netCDF4', 'netcdf4', None),
    ('h5py', None, None),
    ('h5netcdf', None, None),
    ('pyarrow', None, lambda m: m.array([1, 2, 3]).to_pylist()),
    ('zarr', None, lambda m: m.zeros((3,), chunks=3, dtype='f4')),
    ('virtualizarr', None, None),
    ('bottleneck', None, lambda m: m.nansum([1.0, 2.0, float('nan'), 3.0])),
    ('flox', None, None),
    ('pooch', None, None),
    ('dask.array', 'dask', lambda m: m.ones(10, chunks=5).sum().compute()),
    ('distributed', None, None),
    ('dask_gateway', 'dask-gateway', None),
    ('cvxpy', None, lambda m: m.Variable(name='x')),

    # Geo / geoscience
    ('dascore', None, None),
    ('obspy', None, lambda m: m.UTCDateTime('2020-01-01').timestamp),
    ('obsplus', None, None),
    ('pygmt', None, None),

    # Utilities
    ('tqdm', None, lambda m: list(m.tqdm(range(3), disable=True))),
    ('requests', None, None),
    ('yaml', 'pyyaml', lambda m: m.safe_load('a: 1')),

    # Dev tools
    ('pytest', None, None),

    # Jupyter stack & extensions
    ('jupyterhub', None, None),
    ('jupyter_server', None, None),
    ('jupyterlab', None, None),
    ('ipykernel', None, None),
    ('jupyter_resource_usage', 'jupyter-resource-usage', None),
    ('jupyter_ruff', 'jupyter-ruff', None),
    ('jupyter_server_proxy', 'jupyter-server-proxy', None),
    ('jupyterlab_git', 'jupyterlab-git', None),
    ('jupyterlab_myst', 'jupyterlab-myst', None),
    ('jupyterlab_code_formatter', None, None),
    ('jupyterlab_pygments', None, None),
    ('nbdime', None, None),

    # pip packages: EarthScope
    ('earthscope_sdk', 'earthscope-sdk', None),
    ('earthscopestraintools', None, None),

    # pip packages: Jupyter add-ons
    ('jupyterlab_jupyterbook_navigation', None, None),
    ('jupyterlab_topbar_stop_server', 'jupyterlab-topbar-stop-server',
     lambda m: m._jupyter_labextension_paths()),

    # Visualization & data frames
    ('altair', None, lambda m: m.Chart()),
    ('plotly', None, None),
    ('polars', None, lambda m: m.DataFrame({'a': [1, 2]})),
    ('vegafusion', None, None),
    ('vl_convert', 'vl-convert-python', None),
    ('ipympl', None, None),
    ('hvplot', None, None),
    ('holoviews', None, lambda m: m.Curve([1, 2, 3])),
    ('panel', None, None),

    # Interactive widgets
    ('ipywidgets', None, lambda m: m.IntSlider(value=5, min=0, max=10)),
    ('anywidget', None, None),
    ('bqplot', None, None),
    ('ipytree', None, lambda m: m.Node(name='root')),
    ('ipycytoscape', None, lambda m: m.CytoscapeWidget()),
    ('itables', None, None),
    ('ipydatagrid', None, None),
    ('sidecar', None, lambda m: m.Sidecar),
]


@pytest.mark.parametrize('modname, label, smoke', PY_CHECKS,
                         ids=[label or modname for modname, label, _ in PY_CHECKS])
def test_import(modname, label, smoke):
    """Import the module and, if given, run its smoke call."""
    mod = importlib.import_module(modname)
    if smoke is not None:
        smoke(mod)
    print(f"{label or modname} {getattr(mod, '__version__', '')}")


# ── Command-line tools ───────────────────────────────────────────
# (command, version flag)

CLI_CHECKS = [
    ('aws', '--version'),
    ('dot', '-V'),               # graphviz
    ('gmt', '--version'),
    ('gs', '--version'),         # ghostscript
    ('ffmpeg', '-version'),
    ('gh', '--version'),
    ('gh-scoped-creds', '--version'),
    ('ruff', '--version'),
    ('es', '--version'),         # earthscope-cli entry point
]


@pytest.mark.parametrize('cmd, version_flag', CLI_CHECKS,
                         ids=[cmd for cmd, _ in CLI_CHECKS])
def test_cli(cmd, version_flag):
    """The command is on $PATH. Its version is printed if it gives one, but
    (as in test_helpers.cli) a command that doesn't answer the flag still passes."""
    assert shutil.which(cmd), f'{cmd} not on $PATH'
    try:
        r = subprocess.run([cmd, version_flag], capture_output=True, text=True, timeout=10)
        lines = (r.stdout or r.stderr).strip().splitlines()
        version = lines[0][:80] if lines else 'on PATH'
    except (OSError, subprocess.SubprocessError) as exc:
        version = f'on PATH ({type(exc).__name__})'
    print(f'{cmd} {version}')


# ── Security updates ─────────────────────────────────────────────
# Guards the fixes from the Dockerfile's "Security updates" step and
# the certifi/urllib3 pins in environment.yml (see CHANGELOG), so a
# rebuild that silently drops one fails here: e.g. conda-lock.yml
# regenerated without the pins, or a newer base image that brings
# conda-lock back into the base conda install.

CONDA_DIR = Path(os.environ.get('CONDA_DIR', '/srv/conda'))


def test_certifi_no_emsign():
    # The fix is removing this root, so check the bundle itself too,
    # not just the version number.
    import certifi
    assert 'emSign ECC Root CA - G3' not in Path(certifi.where()).read_text(), (
        'certifi still trusts the compromised emSign ECC Root CA - G3')


@pytest.mark.parametrize('dist, minimum', [
    ('certifi', '2026.10.19'),
    ('urllib3', '2.8.0'),
])
def test_min_version(dist, minimum):
    from packaging.version import Version
    v = installed_version(dist)
    assert Version(v) >= Version(minimum), f'{dist} {v} is older than the fixed {minimum}'


def test_system_openssl(minimum='3.0.13-0ubuntu3.16'):
    # Ubuntu's OpenSSL, used by git, wget, apt (Python uses conda's own).
    v = subprocess.run(['dpkg-query', '-W', '-f=${Version}', 'libssl3t64'],
                       capture_output=True, text=True, check=True).stdout.strip()
    newer = subprocess.run(['dpkg', '--compare-versions', v, 'ge', minimum]).returncode == 0
    assert newer, f'libssl3t64 {v} is older than the fixed {minimum} (apt-get upgrade missing?)'


@pytest.fixture(scope='module')
def base_conda_pkgs():
    """The base conda install (build tooling only), as {name: version} from conda-meta."""
    pkgs = {}
    for p in (CONDA_DIR / 'conda-meta').glob('*.json'):
        rec = json.loads(p.read_text())
        pkgs[rec['name']] = rec['version']
    assert pkgs, f'no packages found in {CONDA_DIR}/conda-meta'
    return pkgs


def test_base_conda_removed(base_conda_pkgs):
    leftover = [n for n in ('conda-lock', 'gitpython', 'dulwich', 'virtualenv')
                if n in base_conda_pkgs]
    assert not leftover, f'should have been removed from {CONDA_DIR}: {leftover}'


@pytest.mark.parametrize('name, minimum', [
    ('certifi', '2026.10.19'),
    ('urllib3', '2.8.0'),
    ('cryptography', '50'),
])
def test_base_conda_min_version(base_conda_pkgs, name, minimum):
    from packaging.version import Version
    assert name in base_conda_pkgs, f'{name} not found in {CONDA_DIR}/conda-meta'
    v = base_conda_pkgs[name]
    assert Version(v) >= Version(minimum), f'{name} {v} in {CONDA_DIR} is older than the fixed {minimum}'
