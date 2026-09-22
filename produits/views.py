from rest_framework import generics
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from .models import (
    Category, Brand, ProductType, Product,
    ProductAttribute, ProductAttributeValue,
    ProductImage, Stock, Warehouse, ProductAttributeOption
)
from .serializers import (
    CategorySerializer,
    BrandSerializer,
    ProductTypeSerializer,
    ProductSerializer,
    ProductDetailSerializer ,
    ProductAttributeSerializer,
    ProductAttributeValueReadSerializer,
    ProductAttributeValueWriteSerializer,
    ProductImageSerializer,
    StockSerializer,
    WarehouseSerializer,
    ProductCreateUpdateSerializer,
    ProductAttributeOptionSerializer
)
from rest_framework.parsers import MultiPartParser, FormParser

# CATEGORY
class CategoryListCreateAPIView(generics.ListCreateAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class CategoryRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


# BRAND
class BrandListCreateAPIView(generics.ListCreateAPIView):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    parser_classes = (MultiPartParser, FormParser)  # Important pour
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_context(self):
        return {'request': self.request}
class BrandRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    parser_classes = (MultiPartParser, FormParser)  # Important pour
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_context(self):
        return {'request': self.request}
# PRODUCT TYPE
class ProductTypeListCreateAPIView(generics.ListCreateAPIView):
    queryset = ProductType.objects.all()
    serializer_class = ProductTypeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class ProductTypeRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProductType.objects.all()
    serializer_class = ProductTypeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


# PRODUCT ATTRIBUTE
class ProductAttributeListCreateAPIView(generics.ListCreateAPIView):
    queryset = ProductAttribute.objects.all()
    serializer_class = ProductAttributeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


class ProductAttributeRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProductAttribute.objects.all()
    serializer_class = ProductAttributeSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


# PRODUCT ATTRIBUTE VALUE
class ProductAttributeValueListCreateAPIView(generics.ListCreateAPIView):
    queryset = ProductAttributeValue.objects.all()
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_class(self):
        if self.request.method in ['POST', 'PUT', 'PATCH']:
            return ProductAttributeValueWriteSerializer
        return ProductAttributeValueReadSerializer


class ProductAttributeValueRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProductAttributeValue.objects.all()
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return ProductAttributeValueWriteSerializer
        return ProductAttributeValueReadSerializer


# PRODUCT ATTRIBUTE OPTION
from django_filters.rest_framework import DjangoFilterBackend

class ProductAttributeOptionListCreateAPIView(generics.ListCreateAPIView):
    queryset = ProductAttributeOption.objects.all()
    serializer_class = ProductAttributeOptionSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['attribute']  # Permet de filtrer par ?attribute=ID
    permission_classes = [IsAuthenticatedOrReadOnly]



class ProductAttributeOptionRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProductAttributeOption.objects.all()
    serializer_class = ProductAttributeOptionSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]


# PRODUCT IMAGE
class ProductImageListCreateAPIView(generics.ListCreateAPIView):
    queryset = ProductImage.objects.all()
    serializer_class = ProductImageSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsAuthenticatedOrReadOnly]


class ProductImageRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProductImage.objects.all()
    serializer_class = ProductImageSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsAuthenticatedOrReadOnly]


# WAREHOUSE
class WarehouseListCreateAPIView(generics.ListCreateAPIView):
    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer


class WarehouseRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer


# STOCK
class StockListCreateAPIView(generics.ListCreateAPIView):
    queryset = Stock.objects.all()
    serializer_class = StockSerializer


class StockRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Stock.objects.all()
    serializer_class = StockSerializer


# # PRODUCT
# class ProductListCreateAPIView(generics.ListCreateAPIView):
#     queryset = Product.objects.all()
#     serializer_class = ProductSerializer


# class ProductRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
#     queryset = Product.objects.all()
#     serializer_class = ProductSerializer


class ProductListCreateAPIView(generics.ListCreateAPIView):
    queryset = Product.objects.all()
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return ProductCreateUpdateSerializer
        return ProductDetailSerializer  # GET list utilise lecture enrichie


class ProductRetrieveUpdateDestroyAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Product.objects.all()
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return ProductCreateUpdateSerializer
        return ProductDetailSerializer  # GET détail utilise lecture enrichie
