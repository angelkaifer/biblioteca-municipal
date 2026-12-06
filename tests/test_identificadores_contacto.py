"""Objetos de valor: identificadores con dígito de control, dirección y contacto."""

from dataclasses import FrozenInstanceError

import pytest

from biblioteca import Contacto, Direccion, Documento, Ean, Isbn, Issn
from biblioteca.dominio.identificadores import como_identificador


# --- ISBN-13 ---
def test_isbn_valido_se_normaliza():
    assert Isbn("978-84-376-0494-7").valor == "9788437604947"
    assert Isbn(" 978 84 376 0494 7 ") == Isbn("9788437604947")  # objetos de valor: iguales si valen igual


@pytest.mark.parametrize(
    ("codigo", "mensaje"),
    [
        ("9788437604948", "dígito de control"),  # el bueno acaba en 7
        ("978843760494", "13 dígitos"),
        ("97884376049A7", "13 dígitos"),
        ("1234567890128", "978 o 979"),  # EAN válido, pero no es un libro
    ],
)
def test_isbn_invalido(codigo, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        Isbn(codigo)


def test_isbn_de_otro_tipo():
    with pytest.raises(TypeError):
        Isbn(9788437604947)


# --- ISSN ---
@pytest.mark.parametrize(("codigo", "texto"), [("0378-5955", "0378-5955"), ("1000002x", "1000-002X")])
def test_issn_valido_incluido_control_x(codigo, texto):
    assert str(Issn(codigo)) == texto


@pytest.mark.parametrize("codigo", ["0378-5956", "0378-595", "A378-5955"])
def test_issn_invalido(codigo):
    with pytest.raises(ValueError):
        Issn(codigo)


# --- EAN-13 ---
def test_ean():
    assert str(Ean("8414533041652")) == "8414533041652"
    with pytest.raises(ValueError, match="dígito de control"):
        Ean("8414533041653")


# --- DNI / NIE ---
@pytest.mark.parametrize(("codigo", "nie"), [("12345678z", False), ("X1234567L", True), ("Y0000000Z", True)])
def test_documento_valido(codigo, nie):
    documento = Documento(codigo)
    assert documento.valor == codigo.upper()
    assert documento.es_nie is nie


@pytest.mark.parametrize(
    ("codigo", "mensaje"),
    [("12345678A", "letra"), ("X1234567A", "letra"), ("1234567Z", "DNI"), ("W1234567L", "DNI")],
)
def test_documento_invalido(codigo, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        Documento(codigo)


# --- comunes ---
@pytest.mark.parametrize("objeto", [Isbn("9788437604947"), Documento("12345678Z")])
def test_identificadores_son_inmutables(objeto):
    with pytest.raises(FrozenInstanceError):
        objeto.valor = "otro"


def test_como_identificador_acepta_objeto_o_texto():
    isbn = Isbn("9788437604947")
    assert como_identificador(isbn, Isbn, "El ISBN") is isbn
    assert como_identificador("978-84-376-0494-7", Isbn, "El ISBN") == isbn
    with pytest.raises(TypeError, match="El ISBN debe ser Isbn o str"):
        como_identificador(123, Isbn, "El ISBN")


# --- Dirección ---
def test_direccion_valida():
    direccion = Direccion(" Calle Mayor ", "1", "28013", "Madrid", "Madrid")
    assert str(direccion) == "Calle Mayor 1, 28013 Madrid (Madrid)"


@pytest.mark.parametrize("cp", ["2801", "53000", "00123", "28O13"])
def test_codigo_postal_invalido(cp):
    with pytest.raises(ValueError, match="código postal"):
        Direccion("Calle Mayor", "1", cp, "Madrid", "Madrid")


def test_direccion_con_campo_vacio():
    with pytest.raises(ValueError, match="El municipio no puede estar vacío"):
        Direccion("Calle Mayor", "1", "28013", " ", "Madrid")


# --- Contacto ---
def test_contacto_normaliza_email_y_telefono():
    contacto = Contacto("Ana@Ejemplo.ES", "+34 600 11 22 33")
    assert contacto.email == "ana@ejemplo.es"
    assert contacto.telefono == "600112233"
    assert contacto.direccion is None


@pytest.mark.parametrize("email", ["ana", "ana@", "ana@ejemplo", "a na@ejemplo.es"])
def test_email_invalido(email):
    with pytest.raises(ValueError, match="email"):
        Contacto(email)


@pytest.mark.parametrize("telefono", ["12345", "500000000", "6000000000"])
def test_telefono_invalido(telefono):
    with pytest.raises(ValueError, match="teléfono"):
        Contacto("ana@ejemplo.es", telefono)


def test_contacto_direccion_de_tipo_incorrecto_e_inmutable():
    with pytest.raises(TypeError, match="La dirección debe ser Direccion"):
        Contacto("ana@ejemplo.es", direccion="Calle Mayor 1")
    contacto = Contacto("ana@ejemplo.es")
    with pytest.raises(FrozenInstanceError):
        contacto.email = "otro@ejemplo.es"
