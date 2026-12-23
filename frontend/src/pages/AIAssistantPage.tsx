import React, { useRef, useState } from 'react';
import { errorMessage } from '../api';
import { aiAssistantService } from '../api/services/assistant.service';
import { ollamaService } from '../api/services/ollama.service';
import { platformService } from '../api/services/platform.service';
import { Notice, PageTitle, Panel, useApi } from '../components/ui';

interface Msg { role: 'user' | 'assistant' | 'error' | 'safety'; content: string; meta?: string }

const MODE_LABEL: Record<string, string> = {
  ollama: 'Local Ollama',
  cloud_fallback: 'Cloud fallback',
  data_only: 'Data only (no language model reachable)',
  safety: 'Safety notice (fixed text, no AI)',
};

const AIAssistantPage: React.FC = () => {
  const sources = useApi(() => platformService.sources(), []);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState('');
  const [pending, setPending] = useState(false);
  const [currentModel, setCurrentModel] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const send = async () => {
    const q = input.trim();
    if (!q || pending) return;
    setMessages((m) => [...m, { role: 'user', content: q }]);
    setInput('');
    setPending(true);
    try {
      const r = await aiAssistantService.chat(q);
      setCurrentModel(r.model || null);
      setMessages((m) => [...m, { role: r.mode === 'safety' ? 'safety' : 'assistant', content: r.response, meta: `${MODE_LABEL[r.mode]}${r.model ? ` · ${r.model}` : ''}${r.ollama_unavailable_reason ? ` · ${r.ollama_unavailable_reason}` : ''} · ${r.disclaimer}` }]);
    } catch (e) {
      setMessages((m) => [...m, { role: 'error', content: `Assistant request failed: ${errorMessage(e)}` }]);
    } finally {
      setPending(false);
      setTimeout(() => endRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
    }
  };

  // Load current model on mount
  React.useEffect(() => {
    const loadModel = async () => {
      try {
        const selection = await ollamaService.getSelectedModel();
        setCurrentModel(selection.selected);
      } catch (e) {
        // Ignore if Ollama not available
      }
    };
    loadModel();
  }, []);

  const s = sources.data;
  return (
    <div className="max-w-5xl mx-auto">
      <PageTitle eyebrow="Analyse" title="AI assistant" subtitle="Answers are grounded in current FIRELINE 360 data (weather, stored FIRMS detections, risk outputs)" />
      <Notice tone="warn">
        AI-generated text may be wrong. It is not verified emergency information. In an emergency contact local authorities (112) and the Tamil Nadu Forest Department.
      </Notice>
      {currentModel && (
        <div className="text-xs text-accent mb-2 font-medium">
          Active model: {currentModel}
        </div>
      )}
      {s && (
        <div className="text-xs text-gray-400 mb-3">
          Ollama ({s.ollama.model}): {s.ollama.reachable ? (s.ollama.model_installed ? 'ready' : 'reachable, model not installed') : 'not reachable'} ·
          Cloud fallback: {s.cloud_fallback.enabled ? `enabled (${s.cloud_fallback.provider})` : 'disabled'}
        </div>
      )}
      <Panel>
        <div className="h-[28rem] overflow-y-auto space-y-4 pr-2">
          {messages.length === 0 && <div className="text-gray-400 text-sm">Ask e.g. “Were there any satellite detections in the last week?” or “What do current weather conditions mean for fire risk?”</div>}
          {messages.map((m, i) => (
            <div key={i} className={m.role === 'user' ? 'text-right' : ''}>
              <div className={`inline-block text-left whitespace-pre-wrap p-3 rounded-lg max-w-[85%] text-sm ${m.role === 'user' ? 'bg-blue-700' : m.role === 'error' ? 'bg-red-950 text-red-200' : m.role === 'safety' ? 'bg-amber-950 border border-amber-700 text-amber-100' : 'bg-gray-700'}`}>
                {m.content}
                {m.meta && <div className="text-[11px] text-gray-400 mt-2 border-t border-gray-600 pt-1">{m.meta}</div>}
              </div>
            </div>
          ))}
          {pending && <div className="text-gray-400 text-sm animate-pulse">Gathering platform data and generating answer…</div>}
          <div ref={endRef} />
        </div>
        <div className="flex mt-4">
          <input aria-label="Question for the AI assistant" value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} maxLength={2000}
            placeholder="Ask about detections, weather or risk in the Nilgiris…" className="flex-1 p-3 bg-gray-700 rounded-l-lg focus:outline-none text-sm" />
          <button onClick={send} disabled={pending || !input.trim()} className="bg-blue-700 hover:bg-blue-600 disabled:opacity-50 px-6 rounded-r-lg text-sm">Send</button>
        </div>
      </Panel>
    </div>
  );
};

export default AIAssistantPage;
