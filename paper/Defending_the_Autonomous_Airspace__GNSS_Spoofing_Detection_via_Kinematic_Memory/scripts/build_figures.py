#!/usr/bin/env python3
"""Create vector figures without rerunning, synthesizing, or altering flight results.

Archived metrics are a numeric transcription of the public benchmark CSV.
Time-series polylines are recovered from the authors' supplied vector PDFs;
they are NOT raw telemetry and MUST NOT be used to re-estimate metrics.
Analytical attack profiles and constant-score responses are labeled separately.
Run: python scripts/build_figures.py
Requires numpy, pandas, matplotlib, PyMuPDF. No network access is used.
"""
from __future__ import annotations
from pathlib import Path
import json
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import fitz

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / 'figures'
DATA = ROOT / 'data'
for directory in (FIG, DATA):
    directory.mkdir(parents=True, exist_ok=True)
# Font sizes are specified at physical output size; condition colors are fixed below.
plt.rcParams.update({'font.family':'serif', 'font.size':10, 'axes.labelsize':10,
                     'xtick.labelsize':10, 'ytick.labelsize':10,
                     'legend.fontsize':10, 'pdf.fonttype':42, 'ps.fonttype':42,
                     'axes.linewidth':0.7, 'lines.linewidth':1.35})
CATEGORIES = ['nominal','step_attack','ramp_attack','stealth_attack']
NAMES = ['Nominal','Step','Ramp','Stealth']
DETECTORS = ['IsoForest','Leaky_CUSUM','Mahalanobis']
DNAMES = ['Isolation Forest','Leaky CUSUM','Upper-z (Mahalanobis)']
LINES = ['-', '--', '-.', ':']  # Analytical z-levels only; flight conditions are solid.
CONDITION_COLORS = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
MARKER_COLOR = '#666666'
THRESHOLD_COLOR = '#333333'
ATTACK_START_S = 25.0  # Confirmed by authors: seconds after mission takeoff.


def archived_metrics() -> pd.DataFrame:
    """Transcribe all 120 numeric rows; round delay float artifacts to 2 decimals."""
    rows = []
    values = {
      'step_attack': {
       'Mahalanobis': ([.675,.677,.676,.676,.677,.674,.675,.676,.676,.679],
                      [14.72,14.66,14.70,14.70,14.66,14.76,14.72,14.70,14.68,14.58], [0]*10),
       'Leaky_CUSUM': ([.856,.866,.678,.850,.861,.856,.864,.856,.861,.682],
                      [7.56,7.08,14.62,7.82,7.34,7.58,7.20,7.54,7.34,14.50], [0]*10),
       'IsoForest': ([.993,.991,.987,.998,.944,.995,.991,.994,.988,.981],
                     [np.nan]*4+[3.2]+[np.nan]*5,[1,1,1,1,0,1,1,1,1,1])},
      'ramp_attack': {
       'Mahalanobis': ([.555,.591,.559,.593,.553,.595,.581,.573,.560,.580],
                      [18.50,17.44,18.38,17.38,18.56,17.32,17.74,17.98,18.36,17.76], [0]*10),
       'Leaky_CUSUM': ([.732,.750,.727,.751,.727,.753,.742,.742,.727,.742],
                      [12.70,12.00,12.86,11.96,12.86,11.90,12.30,12.32,12.86,12.30],[0]*10),
       'IsoForest': ([.998,.980,.996,.978,1.,.980,.986,.996,.994,.988],
                     [np.nan,np.nan,.26,np.nan,np.nan,np.nan,np.nan,np.nan,.38,np.nan],
                     [1,1,0,1,1,1,1,1,0,1])},
      'stealth_attack': {
       'Mahalanobis': ([0.]*10,[np.nan]*10,[0]*10),
       'Leaky_CUSUM': ([.537,.528,.546,.544,.541,.553,.522,.517,.545,.548],
                      [19.,19.26,18.74,18.80,18.88,18.56,19.42,19.56,18.78,18.68],[0]*10),
       'IsoForest': ([.993,1.,.996,.990,.998,.988,.998,.994,.994,.993],
                     [np.nan,0.,np.nan,np.nan,np.nan,np.nan,.12,.36,np.nan,np.nan],
                     [1,0,1,1,1,1,0,0,1,1])}}
    for cat in CATEGORIES:
        for i in range(10):
            for det in ['Mahalanobis','IsoForest','Leaky_CUSUM']:
                if cat == 'nominal':
                    f1, latency, fp = 0., np.nan, int(det == 'IsoForest')
                else:
                    f, l, p = values[cat][det]
                    f1, latency, fp = f[i], l[i], p[i]
                rows.append([f'{cat}/flight_{i+1:02d}',cat,det,f1,latency,fp])
    frame = pd.DataFrame(rows, columns=['Flight','Category','Detector','F1_Score','Latency_sec','False_Positive'])
    frame.to_csv(DATA/'archived_benchmark_transcription.csv', index=False)
    summary = frame.groupby(['Category','Detector'],sort=False).agg(
        Mean_F1=('F1_Score','mean'), SD_F1=('F1_Score','std'),
        Mean_Delay=('Latency_sec','mean'), SD_Delay=('Latency_sec','std'),
        Valid_Delay_n=('Latency_sec','count'),
        False_Alert_Flights=('False_Positive','sum')).reset_index()
    summary['Category'] = pd.Categorical(summary.Category, CATEGORIES, ordered=True)
    summary['Detector'] = pd.Categorical(summary.Detector, DETECTORS, ordered=True)
    summary = summary.sort_values(['Category','Detector'])
    summary.to_csv(DATA/'summary_with_denominators.csv',index=False)
    return frame


def canvas(width=3.375, height=2.45):
    fig = plt.figure(figsize=(width,height))
    ax = fig.add_axes([.17,.23,.79,.72])
    ax.grid(True, alpha=.20, linewidth=.5)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    return fig,ax


def save(fig, name):
    fig.savefig(FIG/f'{name}.pdf')
    fig.savefig(FIG/f'{name}.png',dpi=180)
    plt.close(fig)


def line_vertices(drawing):
    points = []
    last = None
    for item in drawing['items']:
        if item[0] != 'l':
            raise ValueError('Expected original vector line segments, not raster curves.')
        a,b = item[1],item[2]
        pa,pb = (a.x,a.y),(b.x,b.y)
        if last is None or math.dist(last,pa)>1e-3:
            if last is not None:
                points.append((np.nan,np.nan))
            points.append(pa)
        points.append(pb)
        last=pb
    return np.array(points,dtype=float)


def extract_traces() -> dict:
    # Axis calibrations are from original grid lines, never fitted to desired results.
    specs = {
      'error': ('original_estimation_error.pdf', [98,99,100,101], 87.89414978,805.52709961,421.1804,373.4162,10.),
      'cusum': ('original_cusum_comparison.pdf', [78,79,80,81],88.73789978,806.37084961,426.61050415,360.2426,5.),
      'stealth_residual': ('original_stealth_internals.pdf',[53,54],94.86374664,805.95123291,223.1125,186.0159,.1),
      'stealth_z': ('original_stealth_internals.pdf',[164],94.86374664,805.95123291,444.09805298,412.6714,1.),
      'stealth_cusum': ('original_stealth_internals.pdf',[264],94.86374664,805.95123291,648.025390625,586.9529,5.)}
    traces={}
    for name,(filename,ids,x0,x50,y0,y1,dy) in specs.items():
        with fitz.open(ROOT/'figure_sources'/filename) as doc:
            drawings=doc[0].get_drawings()
            curves=[]
            for j,idx in enumerate(ids):
                xy=line_vertices(drawings[idx])
                xy[:,0]=(xy[:,0]-x0)*50/(x50-x0)
                xy[:,1]=(y0-xy[:,1])*dy/(y0-y1)
                pd.DataFrame(xy,columns=['plot_time_s','vector_curve_value']).to_csv(
                    DATA/f'vector_trace_{name}_{j+1}.csv',index=False)
                curves.append(xy)
            traces[name]=curves
    return traces


def markers(ax):
    # Author-specified attack-start marker; evaluation labels are not modified.
    ax.axvline(ATTACK_START_S, color=MARKER_COLOR, linestyle=':', linewidth=1.1,
               label=f'Attack start: {ATTACK_START_S:g} s')


def make_figures():
    frame=archived_metrics()
    tr=extract_traces()
    # Preserve the injector equations; express their abscissa in takeoff time.
    tau=np.r_[np.linspace(-ATTACK_START_S,-.001,100),0.,np.linspace(.001,25,300)]
    mission_time = tau + ATTACK_START_S
    active=tau>0
    tp=np.maximum(tau,0)
    biases_p=[np.zeros_like(tau),15.*active,.5*.25*tp**2,.5*.05*tp**2]
    biases_v=[np.zeros_like(tau),5.*active,.25*tp,.05*tp]
    for name,values,ylabel in [('attack_position',biases_p,'East-position bias\n(m)'),
                                ('attack_velocity',biases_v,'East-velocity bias\n(m/s)')]:
        fig,ax=canvas(height=2.48)
        ax.set_position([.18,.24,.78,.47])
        for j,y in enumerate(values):
            ax.plot(mission_time,y,color=CONDITION_COLORS[j],linestyle='-',label=NAMES[j])
        markers(ax)
        ax.set_xlim(0,50)
        ax.set_xlabel('Time after mission takeoff (s)')
        ax.set_ylabel(ylabel)
        handles, labels = ax.get_legend_handles_labels()
        order = [0,2,4,1,3]
        ax.legend([handles[i] for i in order], [labels[i] for i in order],
                  loc='lower left',bbox_to_anchor=(0,1.02),borderaxespad=0.,
                  frameon=False,ncol=2,handlelength=2.,columnspacing=1.1)
        save(fig,name)
    # Analytical response of the implemented recurrence, not a new experiment.
    n=np.arange(0,61)
    fig,ax=canvas(height=2.52)
    for j,z in enumerate([1.5,2.,2.5,3.]):
        s=(z-.5)*(1-.85**n)/.15
        ax.plot(n*.02,s,linestyle=LINES[j],label=fr'$z={z:g}$')
    ax.axhline(10,linestyle='--',linewidth=.9)
    ax.text(1.18,10.45,r'$h=10$',ha='right',fontsize=10)
    ax.set(xlim=(0,1.2),ylim=(0,18),xlabel='Elapsed samples × 0.02 s',ylabel=r'Analytical score $S(n)$')
    ax.legend(loc='lower right',frameon=False,ncol=2)
    save(fig,'analytic_cusum')
    # Re-render the original vector traces. No interpolation of missing peaks.
    for kind,ylabel,limits in [('error','East estimation error\n$e_k$ (m)',(0,85)),
                               ('cusum',r'Unlatched CUSUM score $S_k$',(-1,30))]:
        fig,ax=canvas(width=7,height=2.68)
        ax.set_position([.12,.21,.855,.59])
        for j,xy in enumerate(tr[kind]):
            ax.plot(xy[:,0],xy[:,1],color=CONDITION_COLORS[j],linestyle='-',label=NAMES[j])
        markers(ax)
        if kind=='cusum':
            ax.axhline(10,color=THRESHOLD_COLOR,linestyle='--',linewidth=.9)
            ax.text(49.2,10.8,r'$h=10$',ha='right',fontsize=10)
        ax.set(xlim=(0,50),ylim=limits,xlabel='Time after mission takeoff (s)',ylabel=ylabel)
        handles, labels = ax.get_legend_handles_labels()
        # Matplotlib fills columns first: reorder handles so the first row
        # reads Nominal, Step, Ramp, Stealth from left to right.
        legend = ax.legend(handles[:4], labels[:4],
                  loc='lower left',bbox_to_anchor=(0,1.19),borderaxespad=0.,
                  frameon=False,ncol=4,columnspacing=1.0,handlelength=2.2)
        ax.add_artist(legend)
        ax.legend(handles[4:], labels[4:],
                  loc='lower left',bbox_to_anchor=(0,1.02),borderaxespad=0.,
                  frameon=False,ncol=1,handlelength=2.2)
        save(fig, 'navigation_error' if kind=='error' else 'cusum_profiles')
    # Three independently created charts are assembled in LaTeX, not Python subplots.
    for kind,ylabel,ylim in [('stealth_residual','Mismatch\n(m/s$^2$)',(-.015,.5)),
                             ('stealth_z','Standardized\nfeature $z_k$',(-.9,3.6)),
                             ('stealth_cusum',r'CUSUM state $S_k$',(-.6,16))]:
        fig,ax=canvas(width=7,height=1.87)
        ax.set_position([.12,.28,.855,.48])
        labels=['Residual before 25-sample mean','Shared 25-sample mean'] if kind=='stealth_residual' else [r'$z_k$' if kind=='stealth_z' else r'$S_k$']
        for j,xy in enumerate(tr[kind]):
            color = '#7f7f7f' if kind=='stealth_residual' and j==0 else CONDITION_COLORS[3]
            ax.plot(xy[:,0],xy[:,1],color=color,linestyle='-',label=labels[j],
                    alpha=.6 if kind=='stealth_residual' and j==0 else 1.,
                    linewidth=.9 if j==0 and kind=='stealth_residual' else 1.4)
        if kind=='stealth_z':
            ax.axhline(3,color=THRESHOLD_COLOR,linestyle='--',linewidth=.9,label='Upper-z threshold: 3')
            ax.axhline(2,color=MARKER_COLOR,linestyle='-.',linewidth=.8,label='Constant-input CUSUM boundary: 2')
        if kind=='stealth_cusum':
            ax.axhline(10,color=THRESHOLD_COLOR,linestyle='--',linewidth=.9,label='CUSUM threshold: 10')
        markers(ax)
        ax.set(xlim=(0,50),ylim=ylim,xlabel='Time after mission takeoff (s)',ylabel=ylabel)
        handles, labels = ax.get_legend_handles_labels()
        # The shared time markers are identified in the first panel and caption.
        # Keep all legends outside the data axes, within the fixed-size canvas.
        if kind != 'stealth_residual':
            handles, labels = handles[:-1], labels[:-1]
        ax.legend(handles, labels,loc='lower left',bbox_to_anchor=(0,1.02),
                  borderaxespad=0.,frameon=False,ncol=2 if kind=='stealth_residual' else 3,
                  fontsize=10,handlelength=2,columnspacing=1.2)
        save(fig,kind)
    # Aggregate performance with each plot preserving Nominal, Step, Ramp, Stealth.
    agg=frame.groupby(['Category','Detector']).agg(f1=('F1_Score','mean'),
          latency=('Latency_sec','mean'),n=('Latency_sec','count'),fp=('False_Positive','sum'))
    x=np.arange(4)
    fig,ax=canvas(width=7,height=2.15)
    ax.set_position([.12,.21,.855,.59])
    for j,(det,label) in enumerate(zip(DETECTORS,DNAMES)):
        y=[agg.loc[(c,det),'f1'] for c in CATEGORIES]
        ax.bar(x+(j-1)*.23,y,width=.21,label=label,hatch=['','//','..'][j])
    ax.set(xticks=x,xticklabels=NAMES,ylim=(0,1.20),ylabel='Mean archived, latched F1')
    ax.legend(loc='upper center',ncol=3,frameon=False,fontsize=10)
    ax.text(0,.10,'All 0 by convention',ha='center',fontsize=10)
    save(fig,'f1_comparison')
    fig,ax=canvas(width=7,height=2.15)
    ax.set_position([.12,.21,.855,.59])
    for j,(det,label) in enumerate(zip(DETECTORS,DNAMES)):
        vals=[agg.loc[(c,det),'fp'] for c in CATEGORIES]
        ax.bar(x+(j-1)*.23,vals,width=.21,label=label,hatch=['','//','..'][j])
        for k,v in enumerate(vals):
            ax.text(x[k]+(j-1)*.23,v+.25,str(int(v)),ha='center',fontsize=10)
    ax.set(xticks=x,xticklabels=NAMES,ylim=(0,13),yticks=[0,2,4,6,8,10],ylabel='False-alert flights\n(out of 10)')
    ax.legend(loc='upper center',ncol=3,frameon=False,fontsize=10)
    save(fig,'false_alert_flights')
    fig,ax=canvas(width=7,height=2.66)
    ax.set_position([.09,.22,.885,.72])
    for j,(det,label) in enumerate(zip(DETECTORS,DNAMES)):
        y=np.array([agg.loc[(c,det),'latency'] for c in CATEGORIES])
        ax.plot(x+(j-1)*.15,y,linestyle='none',marker=['o','s','^'][j],markersize=5,label=label)
        for k,v in enumerate(y):
            if np.isfinite(v):
                ax.text(x[k]+(j-1)*.15,v+.8,fr'$n={int(agg.loc[(CATEGORIES[k],det),"n"])}$',ha='center',fontsize=10)
    ax.text(0,7,'Not applicable',ha='center',fontsize=10)
    ax.text(3.12,9,'Upper-z:\nno detection',ha='center',fontsize=10)
    ax.set(xlim=(-.4,3.5),xticks=x,xticklabels=NAMES,ylim=(-1.5,24),ylabel='Conditional reported delay (s)')
    ax.legend(loc='upper center',ncol=3,frameon=False,fontsize=10)
    save(fig,'latency_comparison')
    provenance={
      'metrics':'Numeric transcription of results/metrics/detector_benchmark.csv from the user-referenced repository. No simulation or detector rerun.',
      'time_series':'Line vertices extracted from supplied vector PDFs, not raw telemetry. Axis-mapped coordinates are approximate plotting geometry; use archived CSV for metrics.',
      'analytic_figures':['attack_position','attack_velocity','analytic_cusum'],
      'order':NAMES,
      'time_markers':{'25 s':'Attack start measured from mission takeoff, confirmed by the authors; only plotted vertical event marker'},
      'evaluation_labels':'Original benchmark labels and numeric metrics are preserved, not recomputed against the clarified takeoff-referenced 25 s onset.',
      'mission_time_reference':'Mission takeoff is t=0; attack onset is t=25 s, based on the authors confirmation.',
      'source_plot_clipping':'CUSUM comparison retains original upper limit 30; clipped step peak is not reconstructed.'}
    (DATA/'PROVENANCE.json').write_text(json.dumps(provenance,indent=2))
    print(agg)
    print('Figures and provenance created in',ROOT)

if __name__=='__main__':
    make_figures()
