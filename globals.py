import logging

router_matcher = None

# Logger konfigurieren (ggf. anpassen)
logging.basicConfig(
    level=logging.DEBUG,  # Setze das gewünschte Log-Level
    format='[%(levelname)s] %(message)s'
)

logger = logging.getLogger(__name__)