"""Descriptive pairwise correlations and preselected date comparisons."""

import numpy as np
import pandas as pd


def correlations(pairs):
    rows = []
    for (a, b), group in pairs.groupby(['sensor_a', 'sensor_b'], sort=True):
        group = group.sort_values('date_local')
        changes = group.dropna(subset=['change_a', 'change_b'])
        vectors = [(group.value_a, group.value_b),
                   (group.value_a.rank(method='average'), group.value_b.rank(method='average')),
                   (changes.change_a, changes.change_b)]
        results = []
        for x, y in vectors:
            if len(x) < 2 or x.nunique() < 2 or y.nunique() < 2:
                raise ValueError('Correlation requires at least two nonconstant paired values')
            results.append(float(np.corrcoef(x, y)[0, 1]))
        rows.append({'sensor_a': int(a), 'sensor_b': int(b),
                     'station_a': group.station_a.iloc[0], 'station_b': group.station_b.iloc[0],
                     'n_dates': len(group), 'n_consecutive_changes': len(changes),
                     'pearson_levels': results[0], 'spearman_levels': results[1],
                     'pearson_changes': results[2]})
    return pd.DataFrame(rows)


def pair_distances(coords):
    """Great-circle distance in km between station pairs, keyed by sorted sensor ids."""
    radius = 6371.0088
    lat = np.radians(coords.latitude.to_numpy())
    lon = np.radians(coords.longitude.to_numpy())
    ids = coords.sensor_id.to_numpy()
    result = {}
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            h = (np.sin((lat[j]-lat[i])/2)**2 +
                 np.cos(lat[i])*np.cos(lat[j])*np.sin((lon[j]-lon[i])/2)**2)
            result[tuple(sorted((int(ids[i]), int(ids[j]))))] = float(2*radius*np.arcsin(np.sqrt(h)))
    return result


def plot_comparisons(output, stations, colors, coords=None):
    import matplotlib
    import matplotlib.pyplot as plt
    from chicago_air_quality import figure_style as style
    style.apply_style()
    corr = pd.read_csv(output / 'correlations.csv')
    events = pd.read_csv(output / 'event_comparison.csv')
    checks = []

    # Ranked dot plot: each pair's correlation of levels and of day-to-day changes.
    distances = pair_distances(coords) if coords is not None else {}
    ranked = corr.sort_values(['pearson_levels', 'station_a', 'station_b']).reset_index(drop=True)
    low = float(np.floor(min(ranked.pearson_levels.min(), ranked.pearson_changes.min())*20)/20)
    fig = style.new_figure(10, 6.4, 'Every pair of monitors moved closely together',
                           'Pearson r for each of the 10 monitor pairs · Dec 2025–Feb 2026 · higher = more in step',
                           f'Axis starts at {low:.2f}, not 0, so small differences are visible; r = 1 would mean perfectly in step. '
                           'Levels: 90 paired dates. Changes: 89 paired day-to-day differences. Descriptive only; no significance tests.',
                           top_in=1.25, bottom_in=.95, left_in=2.85, right_in=.4)
    ax = fig.subplots()
    y = np.arange(len(ranked))
    for row, level, change in zip(y, ranked.pearson_levels, ranked.pearson_changes):
        ax.plot([min(level, change), max(level, change)], [row, row], color=style.AXIS, lw=2, zorder=2)
    levels = ax.scatter(ranked.pearson_levels, y, s=70, color=style.EMPHASIS, edgecolors='white',
                        linewidths=1.5, zorder=4, label='Daily levels')
    changes = ax.scatter(ranked.pearson_changes, y, s=62, facecolors='white', edgecolors=style.EMPHASIS,
                         linewidths=1.6, zorder=3, label='Day-to-day changes')
    np.testing.assert_allclose(levels.get_offsets()[:, 0], ranked.pearson_levels, rtol=0, atol=0)
    np.testing.assert_allclose(changes.get_offsets()[:, 0], ranked.pearson_changes, rtol=0, atol=0)
    labels = []
    for row in ranked.itertuples():
        km = distances.get(tuple(sorted((int(row.sensor_a), int(row.sensor_b)))))
        labels.append(f'{row.station_a} – {row.station_b}' + (f'  ({km:.0f} km)' if km is not None else ''))
    ax.set_yticks(y, labels)
    ax.tick_params(axis='y', length=0, labelsize=10, labelcolor=style.INK)
    strongest, weakest = ranked.iloc[-1], ranked.iloc[0]
    ax.text(strongest.pearson_levels, y[-1] + .45, f'{strongest.pearson_levels:.3f}', ha='center',
            va='bottom', fontsize=8.8, color=style.INK)
    ax.text(weakest.pearson_levels, y[0] - .45, f'{weakest.pearson_levels:.3f}', ha='center',
            va='top', fontsize=8.8, color=style.INK)
    ax.set_xlim(low, 1)
    ax.set_ylim(-.9, len(ranked) - .1)
    ax.set_xlabel('Pearson r')
    style.recessive_grid(ax, axis='x')
    ax.spines['left'].set_visible(False)
    ax.legend(loc='lower left', bbox_to_anchor=(0, 1.0), ncol=2, handletextpad=.3, columnspacing=1.4,
              borderaxespad=.3)
    checks.append({'chart': 'station_correlations', 'metric': 'pearson_levels', 'paired_values_matched': len(ranked)})
    checks.append({'chart': 'station_correlations', 'metric': 'pearson_changes', 'paired_values_matched': len(ranked)})
    style.save(fig, output, 'station_correlations')

    unique_dates = events.date_local.nunique()
    labels = {'highest_five_station_mean': 'Highest five-monitor mean',
              'largest_between_station_range': 'Largest between-monitor gap'}
    criteria = list(labels) if unique_dates > 1 else ['highest_five_station_mean']
    first_date = pd.Timestamp(events.date_local.min())
    fig = style.new_figure(10 if unique_dates == 1 else 12, 6.2,
                           f'On {first_date:%B} {first_date.day}, {first_date.year}, monitors read {events.ratio_to_baseline.min():.1f}–'
                           f'{events.ratio_to_baseline.max():.1f}× their typical level'
                           if unique_dates == 1 and (events.ratio_to_baseline > 1).all()
                           else 'Rule-selected dates in context',
                           'Daily mean PM2.5 (µg/m³) on the selected date vs. each monitor\'s median of the other 89 days',
                           'Dates chosen by fixed rules (highest five-monitor mean; largest max–min gap; earliest date on ties). '
                           'Sample extremes, not representative days or evidence of a local source.',
                           top_in=1.25, bottom_in=.85)
    axes = np.atleast_1d(fig.subplots(1, unique_dates, sharey=True, squeeze=False).ravel())
    for ax, criterion in zip(axes, criteria):
        group = events[events.criterion == criterion].set_index('sensor_id').loc[[s for s, _ in stations]]
        x = np.arange(len(stations))
        bars = ax.bar(x, group.pm25, color=colors, width=.56, zorder=2)
        np.testing.assert_allclose([b.get_height() for b in bars], group.pm25, rtol=0, atol=0)
        baseline = ax.scatter(x, group.baseline_median, marker='_', s=900, color=style.EMPHASIS, linewidths=2.5,
                              label='Median of the other 89 days', zorder=4)
        np.testing.assert_allclose(baseline.get_offsets()[:, 1], group.baseline_median, rtol=0, atol=0)
        for i, (value, ratio) in enumerate(zip(group.pm25, group.ratio_to_baseline)):
            ax.text(i, value + .6, f'{value:.1f}', ha='center', va='bottom', fontsize=10.5, weight='bold', color=style.INK)
            ax.text(i, value + 2.6, f'{ratio:.1f}× median', ha='center', va='bottom', fontsize=8.8,
                    color=style.INK_SECONDARY)
        ax.set_xticks(x, [name for _, name in stations])
        ax.tick_params(axis='x', length=0, labelsize=10, labelcolor=style.INK)
        if unique_dates > 1:
            ax.set_title(f'{labels[criterion]} · {group.date_local.iloc[0]}')
        else:
            ax.set_title('Meets both rules: highest five-monitor mean and largest between-monitor gap',
                         fontsize=10.5, weight='normal', color=style.INK_SECONDARY)
        ax.set_ylim(0, float(events.pm25.max())*1.22)
        style.recessive_grid(ax)
        ax.legend(loc='upper left', fontsize=9)
        checks.append({'chart': 'selected_dates', 'criterion': criterion,
                       'values_and_baselines_matched': len(group)})
    axes[0].set_ylabel('Daily mean PM2.5 (µg/m³)')
    style.save(fig, output, 'selected_dates')
    return checks


def findings(output):
    corr = pd.read_csv(output / 'correlations.csv')
    events = pd.read_csv(output / 'event_comparison.csv')
    strongest = corr.loc[corr.pearson_levels.idxmax()]
    weakest = corr.loc[corr.pearson_levels.idxmin()]
    prose = [f'Across the ten unique station pairs, daily Pearson correlations range from '
             f'{corr.pearson_levels.min():.3f} to {corr.pearson_levels.max():.3f}, each using 90 aligned local dates. '
             f'The strongest pair is {strongest.station_a} / {strongest.station_b}; '
             f'the weakest within this sample is {weakest.station_a} / {weakest.station_b}.',
             f'Spearman rank correlations range from {corr.spearman_levels.min():.3f} to '
             f'{corr.spearman_levels.max():.3f}. Pearson correlations of consecutive-day changes range from '
             f'{corr.pearson_changes.min():.3f} to {corr.pearson_changes.max():.3f}, each using 89 changes. '
             'These complementary summaries distinguish concentration levels from day-to-day movement. '
             'They do not test causation, independent observations, or robustness to the 100% coverage policy.']
    for day, dated in events.groupby('date_local', sort=True):
        group = dated.drop_duplicates('sensor_id')
        label = 'highest five-monitor mean and largest between-monitor concentration range' if dated.criterion.nunique() == 2 else (
            'highest five-monitor mean' if dated.criterion.iloc[0] == 'highest_five_station_mean' else 'largest between-monitor concentration range')
        prose.append(f'The date selected for the {label} is {group.date_local.iloc[0]}. '
                     f'Values range from {group.pm25.min():.2f} to {group.pm25.max():.2f} µg/m³; '
                     f'the between-monitor gap is {group.pm25.max()-group.pm25.min():.2f} µg/m³. '
                     f'{int((group.difference_from_baseline > 0).sum())} of five monitors are above their own median '
                     f'of the other 89 days, at {group.ratio_to_baseline.min():.2f}-{group.ratio_to_baseline.max():.2f} times those medians. Coverage on the selected day ranges from '
                     f'{group.percent_coverage.min():.0f}% to {group.percent_coverage.max():.0f}%. '
                     'These dates were chosen by fixed rules with earliest-date tie breaking; no values were removed.')
    if events.date_local.nunique() == 1:
        prose.append('Both selection rules identify the same date, so the figure shows it once. '
                     'The largest between-station gap coincides with a shared elevated day, not a separately established isolated station event.')
    return prose, corr, events
