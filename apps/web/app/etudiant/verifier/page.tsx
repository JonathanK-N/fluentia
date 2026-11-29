"use client";
/** Lien reçu par e-mail : un bouton confirme l’adresse, puis l’étudiant peut se connecter. */
import { useEffect, useState } from "react";
import Link from "next/link";
import { Button } from "../../../components/ui/primitives";
import { Icon } from "../../../components/app-shell/icons";
import { api } from "../../../lib/student-api";

export default function VerifyPage() {
  const [token, setToken] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  useEffect(() => {
    setToken(new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "");
    window.history.replaceState(null, "", window.location.pathname);
    setReady(true);
  }, []);
  async function verify() {
    setBusy(true); setError("");
    try { await api<{ detail: string }>("auth/verify/", "POST", { token }); setDone(true); setToken(""); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  if (done) return <section className="student-card payment-done" aria-labelledby="verif-titre">
    <span className="auth-done-icon" aria-hidden="true"><Icon name="check" size={26} /></span>
    <h1 id="verif-titre" className="page-title">Adresse confirmée !</h1>
    <p>Votre compte Fluentia est activé. Vous pouvez maintenant vous connecter à votre espace étudiant.</p>
    <div className="auth-done-actions"><Link className="button button-primary" href="/etudiant/compte">Se connecter</Link></div>
  </section>;
  return <section className="student-card payment-done" aria-labelledby="verif-titre">
    <span className="auth-done-icon" data-tone="wait" aria-hidden="true"><Icon name="flag" size={24} /></span>
    <h1 id="verif-titre" className="page-title">Confirmer mon adresse e-mail</h1>
    {token ? <>
      <p>Dernière étape : confirmez votre adresse pour activer votre compte. Le lien est valable 24 heures et ne sert qu’une fois.</p>
      <div className="auth-done-actions"><Button loading={busy} onClick={verify}><Icon name="check" size={15} />Confirmer mon adresse</Button></div>
    </> : ready && !error && <p>Ouvrez le lien reçu par e-mail pour confirmer votre adresse. Vous pourrez ensuite vous connecter.</p>}
    {error && <><p role="alert">{error}</p>
      <p>Depuis la page de connexion, vous pouvez demander un nouveau lien.</p>
      <div className="auth-done-actions"><Link className="button button-secondary" href="/etudiant/compte">Aller à la connexion</Link></div></>}
  </section>;
}
