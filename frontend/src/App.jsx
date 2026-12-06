import { useState } from 'react';
import ReactMarkdown from 'react-markdown';

export default function App() {
  // Ces états contiennent les informations affichées dans la page.
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState([]);
  const [level, setLevel] = useState('Débutant');
  const [mode, setMode] = useState('Expliquer');
  const [version, setVersion] = useState('v2');
  const [language, setLanguage] = useState('Français');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function sendQuestion(event) {
    event.preventDefault();
    if (!question.trim() || loading) return;

    const text = question.trim();
    const history = messages;
    const newMessages = [...history, { role: 'user', content: text }];
    setMessages(newMessages);
    setQuestion('');
    setError('');
    setLoading(true);

    try {
      // React envoie les données au serveur Python au format JSON.
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, history, level, mode, version, language }),
        signal: AbortSignal.timeout(180000),
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : 'La question envoyée est invalide.');
      }
      // Six messages correspondent à trois échanges utilisateur/assistant.
      setMessages([...newMessages, { role: 'assistant', content: data.answer }].slice(-6));
    } catch (err) {
      setError(err.name === 'TimeoutError' ? 'Le serveur met trop de temps à répondre.' : err instanceof TypeError ? 'Connexion impossible. Vérifiez que le serveur Python est lancé.' : err.message);
      setMessages(history);
      setQuestion(text); // La question est conservée pour pouvoir réessayer.
    } finally {
      setLoading(false);
    }
  }

  function resetConversation() {
    setMessages([]);
    setQuestion('');
    setError('');
  }

  return (
    <main className="container">
      <h1>Assistant pédagogique</h1>
      <p className="subtitle">Apprendre les bases de Python avec Llama 3.2 3B</p>
      <p className="warning">Les réponses peuvent contenir des erreurs et doivent être vérifiées. Ne saisissez aucune donnée sensible.</p>

      <div className="settings">
        <label>Langue de réponse
          <select value={language} onChange={e => setLanguage(e.target.value)} disabled={loading}>
            <option value="Français">Français</option>
            <option value="English">English</option>
            <option value="العربية">العربية</option>
          </select>
        </label>
        <label>Niveau
          <select value={level} onChange={e => setLevel(e.target.value)} disabled={loading}>
            <option>Débutant</option><option>Intermédiaire</option>
          </select>
        </label>
        <label>Mode
          <select value={mode} onChange={e => setMode(e.target.value)} disabled={loading}>
            <option>Expliquer</option><option>Donner un exemple</option>
            <option>Proposer un exercice</option><option>Corriger</option>
          </select>
        </label>
        <label>Prompt
          <select value={version} onChange={e => setVersion(e.target.value)} disabled={loading}>
            <option value="v1">v1 : simple</option><option value="v2">v2 : détaillé</option>
          </select>
        </label>
      </div>

      <section className="chat" aria-label="Conversation" aria-live="polite" aria-busy={loading}>
        {messages.length === 0 && <p className="empty">Posez une question sur Python.<br />Exemple : Quelle est la différence entre une liste et un tuple ?</p>}
        {messages.map((message, index) => (
          <div key={index} className={`message ${message.role}`} dir="auto">
            <strong>{message.role === 'user' ? 'Vous' : 'Assistant'}</strong>
            {message.role === 'assistant'
              ? <ReactMarkdown disallowedElements={['img']}>{message.content}</ReactMarkdown>
              : <p className="user-text">{message.content}</p>}
          </div>
        ))}
        {loading && <p role="status">L’assistant prépare sa réponse…</p>}
      </section>

      {error && <p className="error" role="alert">{error}</p>}
      <form onSubmit={sendQuestion}>
        <label htmlFor="question">Votre question ou votre code Python</label>
        <textarea id="question" rows={4} maxLength={3000} value={question} onChange={e => setQuestion(e.target.value)} disabled={loading} placeholder="Écrivez ici votre question…" />
        <div className="buttons">
          <button type="submit" disabled={loading || !question.trim()}>{loading ? 'Patientez…' : 'Envoyer'}</button>
          <button type="button" className="secondary" onClick={resetConversation} disabled={loading}>Réinitialiser</button>
        </div>
      </form>
      <p className="note">Historique limité aux 3 derniers échanges, effacé au rechargement. Aucun code n’est exécuté.</p>
    </main>
  );
}
