from rest_framework.pagination import PageNumberPagination


class PaginationStandard(PageNumberPagination):
    """LIS-08 : 12, 24, 36 ou 48 produits par page."""

    page_size = 24
    page_size_query_param = "par_page"
    max_page_size = 100
