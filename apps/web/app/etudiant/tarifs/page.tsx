"use client";
/** Page des tarifs : formules Premium et essais d’oral, avec l’état de l’abonnement en cours. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "../../../components/app-shell/icons";
import { useSession } from "../../../lib/session";
import { PremiumOffers } from "../../../features/student/premium-offers";

const longDate = (value: string) => new Date(value).toLocaleDateString("fr-CA", { day: "numeric", month: "long", year: "numeric" });

export default function TarifsPage() {
  const { profile, ready } = useSession();
  const [message, setMessage] = useState("");
  // Paiement abandonné sur la page de Stripe : retour ici, sans débit.
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("paiement") !== "annule") return;
    window.history.replaceState(window.history.state, "", window.location.pathname);
    setMessage("Paiement annulé : aucun montant n’a été débité.");
  }, []);
  const sub = profile?.subscription;
  return <>
    <div className="page-head"><div>
      <p className="student-eyebrow">Premium</p>
      <h2 className="page-title">Tarifs</h2>
      <p>L’oral face à l’examinateur IA, les Examens TCF complets et tout le reste de Fluentia, sans renouvellement automatique.</p>
    </div></div>
    {message && <p role="status" className="app-notice"><Icon name="close" size={18} />{message}</p>}
    {sub?.status === "premium" && <div className="app-notice premium-notice"><Icon name="trophy" size={18} /><p>Vous avez un abonnement <strong>Premium</strong>{sub.plan_label ? ` (${sub.plan_label.split(" — ")[0]})` : ""}, actif jusqu’au <strong>{sub.premium_until ? longDate(sub.premium_until) : "—"}</strong>
      {sub.speaking_attempts_left !== null ? <> · {sub.speaking_attempts_left} essai{sub.speaking_attempts_left > 1 ? "s" : ""} d’oral restant{sub.speaking_attempts_left > 1 ? "s" : ""}</> : null}.</p></div>}
    {sub?.status === "expired" && <div className="app-notice"><Icon name="clock" size={18} /><p>Votre Premium est terminé. Choisissez une formule pour retrouver l’oral avec l’examinateur IA.</p></div>}
    {ready && !profile && <div className="app-notice"><Icon name="user" size={18} /><p>Créez votre compte gratuit (ou <Link href="/etudiant/compte">connectez-vous</Link>) pour choisir une formule.</p></div>}
    {ready && <PremiumOffers status={sub?.status ?? null} attemptsLeft={sub?.speaking_attempts_left ?? null} setMessage={setMessage} />}
    <p className="student-hint tarifs-back"><Link href="/etudiant/compte#abonnement">← Retour à mon abonnement</Link></p>
  </>;
}
