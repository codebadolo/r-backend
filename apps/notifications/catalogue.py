"""Catalogue des notifications (section 6.2) : canaux par défaut et textes par défaut."""

TRANSACTIONNEL = "transactionnel"
PROMOTIONNEL = "promotionnel"

EVENEMENTS = {
    "message.nouveau": (["plateforme", "email"], "Nouveau message de {expediteur} : {sujet}."),
    "code_verification": (["sms"], "Votre code RohStore : {code}. Valable {minutes} min."),
    "bienvenue": (["email", "whatsapp"], "Bienvenue sur RohStore, {prenom} !"),
    "securite.compte_bloque": (["email", "sms"], "Trop de tentatives : votre compte est bloqué {minutes} min."),
    "commande.en_attente_paiement": (["sms"], "Commande {numero} créée. Payez ici : {lien}"),
    "commande.payee": (["plateforme", "email", "sms", "whatsapp"], "Commande {numero} confirmée. Montant : {montant}."),
    "paiement.echoue": (["sms"], "Paiement de la commande {numero} non abouti. Réessayez : {lien}"),
    "sous_commande.nouvelle": (["plateforme", "sms", "whatsapp", "email"], "Nouvelle commande {numero} à accepter."),
    "sous_commande.relance": (["sms", "whatsapp"], "Rappel : commande {numero} à accepter avant {echeance}."),
    "sous_commande.acceptee": (["plateforme", "email"], "Votre commande {numero} est en préparation."),
    "sous_commande.refusee": (["email", "sms"], "Commande {numero} : articles refusés, remboursement lancé."),
    "sous_commande.expediee": (["email", "sms", "whatsapp"], "Commande {numero} expédiée. Suivi : {suivi}"),
    "sous_commande.en_livraison": (["sms", "whatsapp"], "Livraison aujourd'hui. Code de livraison : {code}"),
    "sous_commande.disponible_retrait": (["sms", "whatsapp"], "Commande {numero} prête à retirer. Code : {code}"),
    "sous_commande.echec_livraison": (["sms"], "Échec de livraison de la commande {numero} : {motif}"),
    "sous_commande.livree": (["email", "whatsapp"], "Commande {numero} livrée. Donnez votre avis !"),
    "sous_commande.annulation_demandee": (["plateforme", "sms"], "Demande d'annulation sur {numero}."),
    "reclamation.nouvelle": (["plateforme", "sms", "email"], "Nouvelle réclamation sur {numero}."),
    "reclamation.proposition": (["email", "sms"], "Le vendeur propose une solution pour {numero}."),
    "reclamation.mediation": (["plateforme", "email"], "Réclamation {numero} passée en médiation."),
    "reclamation.decision": (["email", "sms"], "Décision rendue sur la réclamation {numero}."),
    "remboursement.effectue": (["email", "sms"], "Remboursement de {montant} effectué."),
    "devis.nouvelle_demande": (["plateforme", "email"], "Nouvelle demande de devis {numero}."),
    "devis.recu": (["email", "whatsapp"], "Vous avez reçu un devis pour {numero}."),
    "devis.expire_bientot": (["email"], "Votre devis {numero} expire le {date}."),
    "devis.decision": (["plateforme", "email"], "Devis {numero} : {decision}."),
    "commande.a_approuver": (["email", "whatsapp"], "Commande {numero} à approuver."),
    "message.nouveau": (["plateforme", "email"], "Nouveau message : {sujet}"),
    "avis.decision": (["email"], "Votre avis a été {decision}."),
    "avis.nouveau": (["plateforme"], "Nouvel avis reçu sur {produit}."),
    "alerte.stock_ou_prix": (["email", "whatsapp"], "{produit} : {texte}"),
    "vendeur.candidature": (["email", "sms"], "Votre candidature vendeur : {statut}."),
    "vendeur.offre_refusee": (["plateforme", "email"], "Offre refusée : {motif}"),
    "vendeur.stock_bas": (["plateforme", "email"], "Stock bas : {produit} ({disponible} restants)."),
    "vendeur.document_expire": (["email", "sms"], "Le document {document} expire le {date}."),
    "vendeur.statut": (["plateforme", "email", "sms"], "Votre statut vendeur : {statut}. {motif}"),
    "reversement.resultat": (["plateforme", "email", "sms"], "Reversement de {montant} : {statut}."),
    "reversement.changement_compte": (["sms", "email"], "Changement de compte de reversement demandé."),
    "interne.alerte": (["plateforme", "email"], "{texte}"),
}

PROMOTIONNELS = {"alerte.stock_ou_prix", "panier.abandonne"}
