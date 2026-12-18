# Jaquettes NX
RomM et les régions de blawar/titledb gardent la priorité. Si aucune URL n’est renseignée, 16BitWonder/nx-versions fournit les identifiants de mises à jour (800 converti en 000), Ghostland owned.json les noms et NLib les icônes par identifiant de base. Pour 01007E301AA90000, illustration promotionnelle officielle de Layton en priorité dans ce dernier niveau.

Les listes se chargent en arrière-plan toutes les 12 h. Après la première consultation, actualiser la bibliothèque pour voir les images téléchargées. Cache dans OMNISAVE_DATA/nx-cache. Nouvelle tentative après 30 minutes en cas d’échec. La route /api/nx-icons/{tid} sert uniquement les images déjà en cache. Les requêtes d’icônes communiquent le Title ID manquant au fournisseur externe. OMNISAVE_NX=false désactive le complément. Une URL existante mais cassée ne déclenche pas ce mécanisme.

Construire depuis server/ avec Docker et tester sur un volume neuf. Cette branche inclut le protocole expérimental du laboratoire. Ne pas remplacer la production directement. Tests depuis server/ avec PYTHONPATH=src python -m unittest discover -s tests -p test_nx.py.
