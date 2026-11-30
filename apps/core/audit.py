from .models import JournalAudit


def journaliser(action, objet=None, auteur=None, motif="", request=None, **donnees):
    ip = None
    if request is not None:
        ip = request.META.get("REMOTE_ADDR")
        auteur = auteur or (request.user if request.user.is_authenticated else None)
    return JournalAudit.objects.create(
        action=action,
        auteur=auteur if (auteur and auteur.is_authenticated) else None,
        objet_type=objet._meta.label if objet is not None else "",
        objet_id=str(objet.pk) if objet is not None else "",
        motif=motif,
        donnees=donnees,
        ip=ip,
    )
