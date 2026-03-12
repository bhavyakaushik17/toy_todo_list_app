import { useState, useRef, useEffect } from 'react';
import { agentChat } from './api';
import './AgentChat.css';

/** Extract display text from content; if it's structured output JSON with "response", use that. */
function formatMessageContent(content) {
  if (content == null || typeof content !== 'string') return '';
  const trimmed = content.trim();
  if (trimmed.startsWith('{')) {
    try {
      const parsed = JSON.parse(trimmed);
      if (parsed && typeof parsed.response === 'string') return parsed.response;
    } catch {
      // not JSON or invalid
    }
  }
  return content;
}

export default function AgentChat({ onDone }) {
  const [message, setMessage] = useState('');
  const [messages, setMessages] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  async function handleSubmit(e) {
    e.preventDefault();
    const trimmed = message.trim();
    if (!trimmed || loading) return;
    setLoading(true);
    setError(null);
    try {
      const data = await agentChat(trimmed, sessionId);
      setMessages(data.messages || []);
      setSessionId(data.session_id || null);
      setMessage('');
      onDone?.();
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Request failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="agent-chat">
      <h2>Or ask in natural language</h2>
      <p className="agent-chat-hint">
        e.g. &ldquo;Add buy milk&rdquo;, &ldquo;List my tasks&rdquo;, &ldquo;Mark task 1 done&rdquo;, &ldquo;What are my action items from emails?&rdquo;
      </p>

      <div className="agent-chat-messages" role="log" aria-live="polite">
        {messages.length === 0 && !loading && (
          <p className="agent-chat-empty">Send a message to start. The assistant remembers this conversation.</p>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={`agent-chat-message agent-chat-message--${msg.role}`}>
            <span className="agent-chat-message-role">{msg.role === 'user' ? 'You' : 'Assistant'}</span>
            <p className="agent-chat-message-content">{formatMessageContent(msg.content)}</p>
          </div>
        ))}
        {loading && (
          <div className="agent-chat-message agent-chat-message--assistant">
            <span className="agent-chat-message-role">Assistant</span>
            <p className="agent-chat-message-content agent-chat-message-loading">…</p>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <form onSubmit={handleSubmit} className="agent-chat-form">
        <input
          type="text"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder="Tell me what to do with your tasks…"
          disabled={loading}
        />
        <button type="submit" disabled={loading || !message.trim()}>
          {loading ? '…' : 'Send'}
        </button>
      </form>
      {error && <p className="agent-chat-error">{error}</p>}
    </section>
  );
}
