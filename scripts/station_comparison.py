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


def plot_comparisons(output, stations, colors):
    import matplotlib.pyplot as plt
    corr = pd.read_csv(output / 'correlations.csv')
    events = pd.read_csv(output / 'event_comparison.csv')
    checks = []
    fig, axes = plt.subplots(1, 2, figsize=(12, 6))
    for ax, metric, title in zip(axes, ['pearson_levels', 'pearson_changes'],
                                ['Daily concentration | 90 paired dates', 'Day-to-day change | 89 paired changes']):
        matrix = np.eye(len(stations))
        positions = {sid: i for i, (sid, _) in enumerate(stations)}
        for row in corr.itertuples():
            i, j = positions[row.sensor_a], positions[row.sensor_b]
            matrix[i, j] = matrix[j, i] = getattr(row, metric)
        picture = ax.imshow(matrix, cmap='RdBu_r', vmin=-1, vmax=1)
        np.testing.assert_allclose(picture.get_array(), matrix, rtol=0, atol=0)
        for i in range(len(stations)):
            for j in range(len(stations)):
                ax.text(j, i, f'{matrix[i,j]:.2f}', ha='center', va='center',
                        color='white' if abs(matrix[i,j]) > .65 else '#193144', fontsize=10)
        ax.set_xticks(range(len(stations)), [n for _, n in stations], rotation=40, ha='right')
        ax.set_yticks(range(len(stations)), [n for _, n in stations])
        ax.set_title(title, fontsize=12)
        checks.append({'chart': 'station_correlations', 'metric': metric, 'paired_values_matched': 10})
    fig.suptitle('Do monitors rise and fall together?', fontsize=19, weight='bold', y=.99)
    fig.text(.05, .91, 'Dec 2025-Feb 2026 | Pearson r: -1 = opposite; 0 = no linear association; +1 = together', fontsize=10)
    fig.subplots_adjust(left=.13, right=.87, top=.85, bottom=.24, wspace=.65)
    color_axis = fig.add_axes([.91, .28, .015, .48])
    fig.colorbar(picture, cax=color_axis, label='Pearson r')
    fig.text(.05, .025, 'Same local dates; 75% quality policy. Association does not identify a source or cause. No significance tests.', fontsize=10)
    fig.savefig(output / 'station_correlations.png', dpi=160, bbox_inches='tight')
    fig.savefig(output / 'station_correlations.svg', bbox_inches='tight')
    plt.close(fig)

    unique_dates = events.date_local.nunique()
    fig, axes = plt.subplots(1, unique_dates, figsize=(10 if unique_dates == 1 else 12, 5.8), sharey=True, squeeze=False)
    labels = {'highest_five_station_mean': 'Highest five-monitor mean',
              'largest_between_station_range': 'Largest between-monitor gap'}
    criteria = list(labels) if unique_dates > 1 else ['highest_five_station_mean']
    for ax, criterion in zip(axes.ravel(), criteria):
        group = events[events.criterion == criterion].set_index('sensor_id').loc[[s for s, _ in stations]]
        x = np.arange(len(stations))
        bars = ax.bar(x, group.pm25, color=colors, width=.65)
        np.testing.assert_allclose([b.get_height() for b in bars], group.pm25, rtol=0, atol=0)
        baseline = ax.scatter(x, group.baseline_median, marker='_', s=500, color='#172A3A', linewidths=2.5,
                              label='Median of other 89 days', zorder=4)
        np.testing.assert_allclose(baseline.get_offsets()[:, 1], group.baseline_median, rtol=0, atol=0)
        for i, value in enumerate(group.pm25):
            ax.text(i, value+.65, f'{value:.1f}', ha='center', fontsize=10)
        ax.set_xticks(x, [name for _, name in stations], rotation=30, ha='right')
        label = labels[criterion] if unique_dates > 1 else 'Highest five-monitor mean AND largest between-monitor gap'
        ax.set_title(f'{label}\n{group.date_local.iloc[0]}', fontsize=12)
        ax.set_ylim(0, events.pm25.max()*1.20)
        ax.grid(axis='y', alpha=.18)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, loc='upper left', fontsize=9)
        checks.append({'chart': 'selected_dates', 'criterion': criterion,
                       'values_and_baselines_matched': len(group)})
    axes[0,0].set_ylabel('Daily mean PM2.5 (µg/m³)')
    fig.suptitle('One date meets both selection rules' if unique_dates == 1 else 'Two rule-selected dates in context', fontsize=19, weight='bold', y=.99)
    fig.text(.07, .91, 'Bars: daily concentrations. Dark marks: station median excluding the selected day.', fontsize=10)
    fig.subplots_adjust(left=.08, right=.98, bottom=.23, top=.79, wspace=.15)
    fig.text(.07, .02, 'Sample extremes, not representative days or proof of a local source. All observations retained.', fontsize=9)
    fig.savefig(output / 'selected_dates.png', dpi=160, bbox_inches='tight')
    fig.savefig(output / 'selected_dates.svg', bbox_inches='tight')
    plt.close(fig)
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
