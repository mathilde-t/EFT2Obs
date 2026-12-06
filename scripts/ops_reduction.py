#!/usr/bin/env python3
# coding: utf-8

"""
Reduce the operator set of one sample by the shape effect.

For every ll observable (rows) and operator (columns), at c = cvalue (default 1):
    rate matrix     R = SM-weighted change of the whole histogram, in %
    shape matrix    chi2 = sum_b N_eff,b (e_b - e_tot)^2, grows with the sample size (about N S^2, S = RMS shape)

Mask :          a cell passes if chi2 >= --shape_threshold and signif >= --min_signif (noise)
Collapse down : an operator is kept if it passes in at least --min_obs observables

Usage : ops_reduction.py DYjets_LO_012j_13p6TeV [--cvalue 1] [--shape_threshold 1] [--min_signif 1] [--min_obs 1]
"""

import argparse
import os
import sys
import json
import re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ops_ranking import read_scaling, read_eff_entries, operator_effects
from plot_DYplusJets__labels import VARIABLES, FIT_VARIABLES, SLICE_LABELS

import matplotlib
matplotlib.use('Agg') # no window, only files
import matplotlib.pyplot as plt
import numpy as np


parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument('sample', help='e.g. DYjets_LO_012j_13p6TeV')
parser.add_argument('--cvalue', type=float, default=1., help='Wilson coefficient of every operator (default 1)')
parser.add_argument('--shape_threshold', type=float, default=1., help='threshold 1: minimal shape chi2 (default 1)')
parser.add_argument('--min_signif', type=float, default=1., help='noise mask: minimal signif (default 1)')
parser.add_argument('--min_obs', type=int, default=1, help='threshold 2: minimal number of observables (default 1)')
parser.add_argument('--eos_dir', default='/eos/user/m/mwitt/EFT2Obs', help='parent of the run folders')
parser.add_argument('--output_dir', '-o', default=None, help='default: outputs/<sample>/ops_reduction')
args = parser.parse_args()

# === Matrices [observables] x [operator] ===
observables = []
rate_matrix, shape_matrix, signif_matrix = {}, {}, {}
for var in FIT_VARIABLES + ['ll_nJets']:
    hist = var if var == 'll_nJets' else 'zj_ll_%s' % var
    scaling_file = os.path.join(args.eos_dir, args.sample, 'scaling', 'scaling_%s.json' % hist)
    if not os.path.exists(scaling_file): #e.g. a variables this sample doesn't have
        continue
    observables.append(var)
    rows = operator_effects(read_scaling(scaling_file), args.cvalue, read_eff_entries(scaling_file))
    rate_matrix[var] = {row['operator']: row['total'] for row in rows}
    shape_matrix[var] = {row['operator']: row['chi2'] for row in rows}
    signif_matrix[var] = {row['operator']: row['signif'] for row in rows}

# Columns: sorted by physics category (in this order), then by name. The json has the label, colour, and category of
# each operator; an operator that is not in it goes to 'other'
CATEGORIES = ['2q2l', '4l', '4q', 'incoming', 'outgoing', 'other'] # incoming / outgoing: Zqq / Zll vertex
with open('resources/translate_root_DY.json') as jsonfile: # run from EFT2Obs/
    OPERATORS = json.load(jsonfile)['operators']

def category_order(operator):
    category = OPERATORS[operator]['category'] if operator in OPERATORS else 'other'
    return CATEGORIES.index(category), operator

operators = sorted(rate_matrix[observables[0]], key=category_order)

### Mask (threshold 1) : shape large enough and not MC noise ===
# Drop the shapes below the significance cut (MC noise), then the ones below the shape threshold
def significant(var, operator):
    signif = signif_matrix[var][operator]
    return signif is not None and signif >= args.min_signif

def passes(var, operator):
    return significant(var, operator) and shape_matrix[var][operator] >= args.shape_threshold

### Collapse down (threshold 2) : in how many observables does the operator pass ? ===
n_pass = {operator: sum(passes(var, operator) for var in observables) for operator in operators}
kept = [operator for operator in operators if n_pass[operator] >= args.min_obs]
dropped = [operator for operator in operators if n_pass[operator] < args.min_obs]

### === Plot the results ===
output_dir = args.output_dir or os.path.join('outputs', args.sample, 'ops_reduction')
os.makedirs(output_dir, exist_ok=True)

# The matrices as 2d arrays : rows <-> observables, columns <-> operators
rate = np.array([[rate_matrix[var][operator] for operator in operators] for var in observables])
shape = np.array([[shape_matrix[var][operator] for operator in operators] for var in observables])
passing = np.array([[passes(var,operator) for operator in operators] for var in observables])

# Same width and fixed margins (in inches) for all plots, so that the operator columns line up when the plots
# are put underneath each other; the projection keeps the space of the colour bar empty
fig_width = 3.0 + 0.35 * len(operators)
margin_left, margin_right, margin_bottom, margin_top = 1.8, 0.6, 0.8, 0.4
cbar_gap, cbar_width = 0.1, 0.2

# Axis labels in math mode (matplotlib: $...$). The technical names stay the keys of the matrices
TRANSLATIONS = {op: entry['label'] for op, entry in OPERATORS.items()}

def observable_label(var):
    """Observable in math mode, with the m_ll range for the slices"""
    if var == 'll_nJets':
        return r'$N_{\mathrm{jets}}$'
    label = VARIABLES[var][0].split(' = ')[0] # symbol only, without its definition
    if var == 'mll_short':
        label = SLICE_LABELS[var] # the range already contains m_ll
    elif var in SLICE_LABELS:
        label += r',\ ' + SLICE_LABELS[var]
    return '$%s$' % label

def operator_label(operator):
    """Operator in math mode, from its ROOT label; technical name if it has none"""
    if operator not in TRANSLATIONS:
        return operator
    label = re.sub(r'#\[\]\{(.+)\}_', r'[\1]_', TRANSLATIONS[operator]) # ROOT brackets
    return '$%s$' % label.replace('Re[', r'\mathrm{Re}[').replace('#Box', '□') # mathtext has no \Box

def draw_operator_axis(ax):
    """Operator labels on the x axis, each with a box in the colour of the operator (as in plot_DYplusJets.py)"""
    ax.set_xticks(range(len(operators)), [operator_label(op) for op in operators], rotation=45, ha='right', rotation_mode='anchor', fontsize=7)
    ax.tick_params(axis='x', pad=11) # in points: room for the boxes between the ticks and the labels
    # x in columns, y = 9 points below the axis, so that the boxes are at the same place in every plot
    below_axis = ax.get_xaxis_transform() + matplotlib.transforms.ScaledTranslation(0., -9. / 72., ax.figure.dpi_scale_trans)
    for col, operator in enumerate(operators):
        if operator in OPERATORS:
            ax.plot(col, 0., marker='s', markersize=6, color=OPERATORS[operator]['color'], markeredgewidth=0,
                    transform=below_axis, clip_on=False, scalex=False, scaley=False)


def new_figure(height):
    """Figure with the plot area and the colour bar area at the same place in every plot"""
    fig = plt.figure(figsize=(fig_width, height))
    ax_width = fig_width - margin_left - cbar_gap - cbar_width - margin_right
    ax_height = height - margin_bottom - margin_top
    ax = fig.add_axes([margin_left / fig_width, margin_bottom / height, ax_width / fig_width, ax_height / height])
    cax = fig.add_axes([(margin_left + ax_width + cbar_gap) / fig_width, margin_bottom / height,
                        cbar_width / fig_width, ax_height / height])
    return fig, ax, cax


def draw_matrix(values, name, title, cmap, vmin, vmax, log=False):
    """Observables (y) vs operators (x), value as colour and number: masked cells stay empty"""
    fig, ax, cax = new_figure(max(3., margin_bottom + margin_top + 0.3 * len(observables)))
    # log = True for the chi2 (0.01 to > 1000), linear for the rate R
    norm = matplotlib.colors.LogNorm(vmin=vmin, vmax=vmax) if log else matplotlib.colors.Normalize(vmin=vmin, vmax=vmax)
    image = ax.imshow(values, cmap=cmap, norm=norm, aspect='auto', origin='lower')
    for row, col in zip(*np.nonzero(~np.ma.getmaskarray(values))):
        ax.text(col, row, '%.2g' % values[row, col] if log else '%.1f' % values[row, col], ha='center', va='center', fontsize=5)

    draw_operator_axis(ax)
    ax.set_yticks(range(len(observables)), [observable_label(var) for var in observables], fontsize=7)
    ax.set_title('%s, c = %g: %s' % (args.sample, args.cvalue, title), loc='left', fontsize=9)

    fig.colorbar(image, cax=cax)

    for extension in ('png', 'pdf'):
        fig.savefig(os.path.join(output_dir, '%s.%s' % (name, extension)), dpi=300)
    plt.close(fig)

## Step 1 : shape (gold) and rate (blue-red, diverging around 0: blue = more events, red = fewer)
draw_matrix(np.ma.masked_equal(shape, 0.), 'shape_matrix', 'shape chi2', 'YlOrBr', 0.01, 100., log=True)
draw_matrix(np.ma.masked_equal(rate, 0.), 'rate_matrix', 'rate R [%]', 'RdBu', -15., 15.)

## Step 2 : mask (threshold 1) : cells that fail are masked i.e. empty
draw_matrix(np.ma.masked_array(shape, mask=~passing), 'masked_matrix',
            'shape chi2 >= %g, signif >= %g' % (args.shape_threshold, args.min_signif), 'Greens', args.shape_threshold, 100., log=True)

## Step 3 : collapse down (threshold 2) : number of passing observables per operator
fig, ax, cax = new_figure(3.)
cax.set_visible(False) # no colour bar, only its space, so that the columns line up with the matrices
ax.bar(range(len(operators)), passing.sum(axis=0), color=['#005f46' if op in kept else 'lightgrey' for op in operators])
ax.axhline(args.min_obs, linestyle='--', color='black', linewidth=1)
draw_operator_axis(ax)
ax.set_xlim(-0.5, len(operators) - 0.5)
ax.set_ylabel('observables passing')
ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True)) # a number of observables: integer ticks only
ax.set_title('%s: kept %d / %d (>= %d observables)' % (args.sample, len(kept), len(operators), args.min_obs), loc='left', fontsize=9)
for extension in ('png', 'pdf'):
    fig.savefig(os.path.join(output_dir, 'operator_projection.%s' % extension), dpi=300)
plt.close(fig)