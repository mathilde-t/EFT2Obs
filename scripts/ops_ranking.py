#!/usr/bin/env python3
# coding: utf-8

"""
Effect of each operator on one histogram, from its scaling_<hist>.json. Run directly, it prints the ranking of
the operators. ops_reduction.py imports its functions, so that both use the same formulas.

Usage: ops_ranking.py scaling_zj_ll_pTll.json [cvalue=1] [--sort total|linear|shape|chi2]

Usage, from another script in scripts/:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ops_ranking import read_scaling, read_eff_entries, operator_effects

    scaling = read_scaling('scaling_zj_ll_pTll.json')
    rows = operator_effects(scaling, 1.)                    # without chi2
    rows = operator_effects(scaling, 1., read_eff_entries('scaling_zj_ll_pTll.json'))  # with chi2

One row per operator (dict), operator set to `wilson_coeff`, all others 0, effects in %:
    operator   name
    total      SM-weighted change of the whole histogram (rate), linear + quadratic
    linear                -"-                              , interference term only
    bin_min    most negative change in one bin
    bin_max    most positive change in one bin
    shape      bin_max - bin_min, the spread of the ratio to the SM. 0 = pure rescaling.
    shape_rms  S = sqrt( sum_b w_b (e_b - e_tot)^2 ), w_b = SM fraction of bin b: the typical change of the shape,
               rate removed. Independent of the sample size; chi2 = N * (S/100)^2 for unweighted events.
    signif     shape / sqrt(delta_min^2 + delta_max^2): is the shape real in the simulation ? None if one of the
               two bins has no estimated uncertainty (e.g. a single MC event).
    min_bin    bin of bin_min (0 = first bin)
    max_bin    bin of bin_max
    chi2       sum_b N_eff,b (e_b - e_tot)^2, the shape in units of the MC statistical uncertainty of each SM bin.
               None without eff_entries.
All bin quantities use every bin with SM events (used_bins). Empty bins carry no information.
"""

import argparse
import json
import math


# === Read the inputs ===
def read_scaling(scaling_file):
    """The scaling_<hist>.json of get_scaling.py, as a dict"""
    with open(scaling_file) as scaling_json:
        return json.load(scaling_json)

def read_eff_entries(scaling_file):
    """N_eff per bin of the SM, from scaling_<hist>_raw.json next to the scaling file (get_scaling.py --save-raw).
    The SM is the first term. sumW2 and sumW scale together in finalize() => N_eff,b = sumW_b^2 / sumW2_b"""
    raw_file = scaling_file[:-len('.json')] + '_raw.json'
    with open(raw_file) as raw_json:
        raw = json.load(raw_json)
    sm_sumW, sm_sumW2 = raw['sumW'][0], raw['sumW2'][0]
    return [sumW**2 / sumW2 if sumW2 > 0 else 0. for sumW, sumW2 in zip(sm_sumW, sm_sumW2)]

def read_terms(scaling):
    """Linear terms A_b (one operator) and quadratic terms B_b (the same operator twice), with their MC
    uncertainties, as {operator: per-bin list}. Cross terms are not used."""
    linear_terms, quad_terms = {}, {}
    linear_uncerts, quad_uncerts = {}, {}
    for term_params, term_values, term_uncerts in scaling['terms']:
        if len(term_params) == 1:
            linear_terms[term_params[0]] = term_values
            linear_uncerts[term_params[0]] = term_uncerts
        elif term_params[0] == term_params[1]:
            quad_terms[term_params[0]] = term_values
            quad_uncerts[term_params[0]] = term_uncerts
    return linear_terms, quad_terms, linear_uncerts, quad_uncerts


# === Rate and shape effect for each operator ===
def operator_effects(scaling, wilson_coeff=1., eff_entries=None):
    """One row (dict) per operator with the keys of the module docstring, in the order of the scaling file"""
    sm_xsec = scaling['sm_vals'] # SM cross section per bin, pb
    sm_xsec_total = sum(sm_xsec)
    used_bins = [bin_idx for bin_idx, sm_bin in enumerate(sm_xsec) if sm_bin > 0] # bins with SM events
    linear_terms, quad_terms, linear_uncerts, quad_uncerts = read_terms(scaling)

    rows = []
    for operator in linear_terms:
        no_quad_term = [0.] * len(sm_xsec) # an operator without quadratic term (if scaling is run for linear terms only)
        linear_term, linear_uncert = linear_terms[operator], linear_uncerts[operator]
        quad_term, quad_uncert = quad_terms.get(operator, no_quad_term), quad_uncerts.get(operator, no_quad_term)

        # effect per bin: e_b = A_b * c + B_b * c^2
        total_effect = [linear_term[bin_idx] * wilson_coeff + quad_term[bin_idx] * wilson_coeff**2 for bin_idx in range(len(sm_xsec))]
        linear_effect = [linear_term[bin_idx] * wilson_coeff for bin_idx in range(len(sm_xsec))]

        # rate change of the whole histogram, linear + quadratic
        total_rate_change = sum(sm_bin * effect_bin for sm_bin, effect_bin in zip(sm_xsec, total_effect)) / sm_xsec_total * 100. # in %
        linear_rate_change = sum(sm_bin * effect_bin for sm_bin, effect_bin in zip(sm_xsec, linear_effect)) / sm_xsec_total * 100. # in %
        rate_effect = total_rate_change / 100.

        # shape: spread of the effect over the bins, highest bin minus lowest bin
        min_bin = min(used_bins, key=lambda bin_idx: total_effect[bin_idx])
        max_bin = max(used_bins, key=lambda bin_idx: total_effect[bin_idx])
        shape = total_effect[max_bin] - total_effect[min_bin]

        # RMS shape: deviation of each bin from the rate change, weighted by the SM fraction of the bin
        shape_rms = math.sqrt(sum(sm_xsec[bin_idx] / sm_xsec_total * (total_effect[bin_idx] - rate_effect)**2 for bin_idx in used_bins))

        # MC uncertainty of the change in a bin: delta = sqrt( (delta_A * c)^2 + (delta_B * c^2)^2 ),
        # uncertainties of A_b * c and B_b * c^2 added in quadrature
        def effect_uncert(bin_idx):
            return math.hypot(linear_uncert[bin_idx] * wilson_coeff, quad_uncert[bin_idx] * wilson_coeff**2)

        # significance of the shape: is it real in the simulation ? or noise ?
        bin_min_uncert, bin_max_uncert = effect_uncert(min_bin), effect_uncert(max_bin)
        if bin_min_uncert > 0 and bin_max_uncert > 0:
            signif = shape / math.hypot(bin_min_uncert, bin_max_uncert)
        else:
            signif = None # one of the two bins has no estimated uncertainty (e.g. a single MC event)

        # chi2 of the shape: delta_b = 1 / sqrt(N_eff,b) -> chi2 = sum_b N_eff,b * (e_b - e_tot)^2 (only with eff_entries)
        shape_chi2 = None
        if eff_entries is not None:
            shape_chi2 = sum(eff_entries[bin_idx] * (total_effect[bin_idx] - rate_effect)**2 for bin_idx in used_bins)

        rows.append({
            'operator': operator,
            'total': total_rate_change,
            'linear': linear_rate_change,
            'bin_min': total_effect[min_bin] * 100.,
            'bin_max': total_effect[max_bin] * 100.,
            'shape': shape * 100.,
            'shape_rms': shape_rms * 100.,
            'signif': signif,
            'min_bin': min_bin,
            'max_bin': max_bin,
            'chi2': shape_chi2,
            })
    return rows


def zero_operators(rows):
    """Operators that are zero in every used bin: they do not enter this histogram"""
    return sorted(row['operator'] for row in rows if row['bin_min'] == 0 and row['bin_max'] == 0)


# === Print the ranking of one histogram ===
def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file', help='scaling_<hist>.json from get_scaling.py')
    parser.add_argument('cvalue', nargs='?', type=float, default=1., help='Wilson coefficient value (default 1)')
    parser.add_argument('--sort', choices=['total', 'linear', 'shape', 'chi2'], default='total',
                        help='sort by |total|, |linear|, shape, or chi2')
    args = parser.parse_args()

    # N_eff per bin is only needed for chi2: without --sort chi2 no raw file is read, chi2 is printed as n/a
    eff_entries, raw_file = None, None
    if args.sort == 'chi2':
        raw_file = args.file[:-len('.json')] + '_raw.json'
        eff_entries = read_eff_entries(args.file)

    scaling = read_scaling(args.file)
    rows = operator_effects(scaling, args.cvalue, eff_entries)
    rows.sort(key=lambda row: -abs(row[args.sort]))

    sm_xsec = scaling['sm_vals']
    n_used_bins = sum(sm_bin > 0 for sm_bin in sm_xsec) # bins with SM events
    print('%s, c = %g, one operator at a time, sorted by %s, %d/%d bins used, chi2 from the MC statistics of %s' % (
        args.file, args.cvalue, args.sort, n_used_bins, len(sm_xsec), raw_file or 'n/a (only with --sort chi2)'))
    print('%-10s %9s %9s %9s %9s %9s %9s %8s %8s %11s' % ('operator', 'total %', 'linear %', 'bin min %', 'bin max %',
                                                           'shape %', 'signif', 'min@bin', 'max@bin', 'chi2'))
    zero_ops = zero_operators(rows)
    for row in rows:
        if row['operator'] in zero_ops:
            continue
        signif_str = 'n/a' if row['signif'] is None else '%.1f' % row['signif']
        chi2_str = 'n/a' if row['chi2'] is None else '%.4g' % row['chi2']
        print('%-10s %+9.3f %+9.3f %+9.3f %+9.3f %9.3f %9s %8d %8d %11s' % (
            row['operator'], row['total'], row['linear'], row['bin_min'], row['bin_max'],
            row['shape'], signif_str, row['min_bin'], row['max_bin'], chi2_str))
    print('zero in this histogram: ' + ' '.join(zero_ops))


if __name__ == '__main__':
    main()
