"use client";
/** Retour de Stripe après un paiement réussi : on vérifie la séance, puis on affiche le reçu. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "../../../components/app-shell/icons";
import { api } from "../../../lib/student-api";
import { useSession } from "../../../lib/session";

type Receipt = { status: string; name: string; amount: number; currency: string; email: string; premium_until: string | null };
const dollars = (cents: number) => `${(cents / 100).toLocaleString("fr-CA", { minimumFractionDigits: 2 })} $ US`;
const longDate = (value: string) => new Date(value).toLocaleDateString("fr-CA", { day: "numeric", month: "long", year: "numeric" });

export default function PaymentPage() {
  const { refresh } = useSession();
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [state, setState] = useState<"checking" | "paid" | "pending" | "missing">("checking");
  useEffect(() => {
    const session = new URLSearchParams(window.location.search).get("seance");
    window.history.replaceState(window.history.state, "", window.location.pathname);
    if (!session) { setState("missing"); return; }
    let active = true;
    (async () => {
      // Le webhook de Stripe peut arriver quelques secondes après le retour : on revérifie un instant.
      for (let attempt = 0; attempt < 6 && active; attempt++) {
        try {
          const data = await api<Receipt>(`auth/billing/checkout/${encodeURIComponent(session)}/`);
          if (data.status === "paid") { if (active) { setReceipt(data); setState("paid"); await refresh(); } return; }
        } catch { /* nouvel essai dans un instant */ }
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
      if (active) setState("pending");
    })();
    return () => { active = false; };
  }, [refresh]);

  return <section className="student-card payment-done" aria-labelledby="paiement-titre" aria-live="polite">
    {state === "checking" && <><span className="auth-done-icon" data-tone="wait" aria-hidden="true"><Icon name="clock" size={26} /></span>
      <h1 id="paiement-titre" className="page-title">Confirmation de votre paiement…</h1>
      <p>Un instant : nous vérifions votre paiement auprès de Stripe.</p></>}
    {state === "paid" && receipt && <>
      <span className="auth-done-icon" aria-hidden="true"><Icon name="check" size={26} /></span>
      <h1 id="paiement-titre" className="page-title">Paiement reçu, merci !</h1>
      <p>Un message de confirmation a été envoyé à <strong>{receipt.email}</strong>.</p>
      <dl className="payment-receipt">
        <div><dt>Achat</dt><dd>{receipt.name}</dd></div>
        <div><dt>Montant</dt><dd>{dollars(receipt.amount)}</dd></div>
        {receipt.premium_until && <div><dt>Premium actif jusqu’au</dt><dd>{longDate(receipt.premium_until)}</dd></div>}
      </dl>
      <div className="auth-done-actions">
        <Link className="button button-primary" href="/etudiant"><Icon name="home" size={15} />Retour à l’accueil</Link>
        <Link className="button button-secondary" href="/etudiant/compte#abonnement">Voir mon abonnement</Link>
      </div></>}
    {state === "pending" && <>
      <span className="auth-done-icon" data-tone="wait" aria-hidden="true"><Icon name="clock" size={26} /></span>
      <h1 id="paiement-titre" className="page-title">Paiement en cours de confirmation</h1>
      <p>Stripe n’a pas encore confirmé votre paiement. Rechargez cette page dans quelques minutes ; un e-mail de confirmation vous sera envoyé dès que c’est fait. Écrivez-nous si rien n’apparaît.</p>
      <div className="auth-done-actions"><Link className="button button-secondary" href="/etudiant/compte#abonnement">Voir mon abonnement</Link></div></>}
    {state === "missing" && <>
      <h1 id="paiement-titre" className="page-title">Aucun paiement à confirmer</h1>
      <p>Retrouvez vos formules et votre abonnement dans votre profil.</p>
      <div className="auth-done-actions"><Link className="button button-primary" href="/etudiant/compte#abonnement">Mon abonnement</Link></div></>}
  </section>;
}
