import React from 'react';
import { Envelope } from '../api/services/intel.service';
import { Freshness, KindTag } from '../design';

/** Freshness badge: stale data is always labelled stale with its age, never shown as live. */
export const FreshnessBadge: React.FC<{ f?: string | null; age?: number | null }> = ({ f, age }) => <Freshness f={f} age={age} />;

/** What kind of information a value is (observation, prediction, simulation…). */
export const KindBadge: React.FC<{ kind: string }> = ({ kind }) => <KindTag kind={kind} />;

/** Provenance/limitations footer for any envelope. */
export const EnvelopeFooter: React.FC<{ env: Envelope<unknown> }> = ({ env }) => (
  <div className="mt-3 space-y-1 border-t border-line pt-2.5 text-xs text-fg-muted">
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <KindTag kind={env.kind} />
      {env.quantity && <span>Quantity: {env.quantity}</span>}
      {env.model_version && <span>· model {env.model_version}</span>}
      {env.data_as_of && <span>· data as of {env.data_as_of}</span>}
    </div>
    {env.limitations.length > 0 && (
      <ul className="space-y-0.5 text-fg-subtle">
        {env.limitations.map((l) => <li key={l} className="flex gap-1.5"><span aria-hidden className="text-warning">•</span>{l}</li>)}
      </ul>)}
  </div>
);
