import csv
import logging
from pathlib import Path
from urllib.parse import urljoin

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC

from config import settings

logger = logging.getLogger(__name__)

CENTROS_CUSTO = {
    "Tecnologia": "CC-100",
    "Limpeza": "CC-200",
    "Logistica": "CC-300",
    "Logística": "CC-300",
    "Escritorio": "CC-400",
    "Escritório": "CC-400",
    "Marketing": "CC-500"
}


def localizar(driver, seletores):
    for tipo, seletor in seletores:
        elementos = driver.find_elements(tipo, seletor)
        if elementos:
            return elementos[0]
    raise NoSuchElementException("Campo não encontrado")


def texto_elemento(elemento, seletores):
    for tipo, seletor in seletores:
        encontrados = elemento.find_elements(tipo, seletor)
        if encontrados:
            return encontrados[0].text.strip()
    return ""


def valor_decimal(texto):
    from decimal import Decimal, InvalidOperation

    valor = str(texto or "").replace("R$", "").replace(" ", "")
    valor = valor.replace(".", "").replace(",", ".")

    try:
        return Decimal(valor)
    except InvalidOperation:
        return Decimal("0")


def obter_driver():
    opcoes = webdriver.ChromeOptions()
    opcoes.add_argument("--start-maximized")
    opcoes.add_argument("--disable-notifications")
    opcoes.add_argument("--disable-popup-blocking")
    return webdriver.Chrome(options=opcoes)


def fazer_login(driver, espera):
    driver.get(settings.PORTAL_URL)

    usuario = localizar(driver, [
        (By.ID, "usuario"),
        (By.ID, "username"),
        (By.NAME, "usuario"),
        (By.NAME, "username"),
        (By.CSS_SELECTOR, "input[type='text']")
    ])

    senha = localizar(driver, [
        (By.ID, "senha"),
        (By.ID, "password"),
        (By.NAME, "senha"),
        (By.NAME, "password"),
        (By.CSS_SELECTOR, "input[type='password']")
    ])

    usuario.clear()
    usuario.send_keys(settings.PORTAL_USUARIO)

    senha.clear()
    senha.send_keys(settings.PORTAL_SENHA)

    botao = localizar(driver, [
        (By.CSS_SELECTOR, "button[type='submit']"),
        (By.CSS_SELECTOR, "input[type='submit']"),
        (By.XPATH, "//button[contains(translate(., 'ENTRARLOGIN', 'entrarlogin'), 'entrar')]"),
        (By.XPATH, "//button[contains(translate(., 'ENTRARLOGIN', 'entrarlogin'), 'login')]")
    ])

    botao.click()

    espera.until(
        lambda navegador: (
            "login" not in navegador.current_url.lower()
            or bool(navegador.find_elements(By.TAG_NAME, "table"))
        )
    )


def extrair_linha(linha):
    celulas = linha.find_elements(By.TAG_NAME, "td")
    valores = [celula.text.strip() for celula in celulas]

    if len(valores) < 5:
        return None

    return {
        "numero": valores[0],
        "fornecedor": valores[1],
        "cnpj": valores[2],
        "categoria": valores[3],
        "valor": valores[4],
        "vencimento": valores[5] if len(valores) > 5 else ""
    }


def coletar_pendencias(driver, espera):
    pendencias = []
    paginas_visitadas = set()

    while True:
        espera.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "#tabela-faturas tbody tr")
            )
        )

        linhas = driver.find_elements(
            By.CSS_SELECTOR, "#tabela-faturas tbody tr"
        )

        for linha in linhas:
            registro = extrair_linha(linha)
            if registro and registro["numero"]:
                if registro["numero"] not in paginas_visitadas:
                    pendencias.append(registro)
                    paginas_visitadas.add(registro["numero"])

        info = driver.find_element(By.ID, "info-pagina")
        texto_anterior = info.text
        proximo = driver.find_element(By.ID, "proxima")

        if proximo.get_attribute("disabled") is not None:
            break

        driver.execute_script("arguments[0].click();", proximo)

        try:
            espera.until(
                lambda d: d.find_element(By.ID, "info-pagina").text
                != texto_anterior
            )
        except TimeoutException:
            logger.warning("A pagina??o n?o avan?ou: %s", texto_anterior)
            break

    return pendencias


def localizar_linha_por_numero(driver, numero):
    linhas = driver.find_elements(By.CSS_SELECTOR, "table tbody tr")

    for linha in linhas:
        if numero in linha.text:
            return linha

    return None


def aprovar_fatura(driver, espera, numero, categoria):
    import re

    centro = CENTROS_CUSTO.get(categoria)
    if not centro:
        raise ValueError(
            f"Categoria sem centro de custo configurado: {categoria}"
        )

    aba_principal = driver.current_window_handle
    lista_url = urljoin(driver.current_url, "faturas.html")

    try:
        driver.get(lista_url)
        espera.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "#tabela-faturas tbody tr")
            )
        )

        link_aprovacao = None

        while True:
            linhas = driver.find_elements(
                By.CSS_SELECTOR, "#tabela-faturas tbody tr"
            )

            for linha in linhas:
                if linha.get_attribute("data-numero") == numero:
                    link_aprovacao = linha.find_element(
                        By.CSS_SELECTOR, "a.aprovar"
                    ).get_attribute("href")
                    break

            if link_aprovacao:
                break

            info = driver.find_element(By.ID, "info-pagina")
            texto_anterior = info.text
            proximo = driver.find_element(By.ID, "proxima")

            if proximo.get_attribute("disabled") is not None:
                raise NoSuchElementException(
                    f"Fatura {numero} n?o encontrada na lista"
                )

            driver.execute_script("arguments[0].click();", proximo)
            espera.until(
                lambda d: d.find_element(By.ID, "info-pagina").text
                != texto_anterior
            )

        driver.get(link_aprovacao)

        espera.until(
            lambda d: d.find_element(By.ID, "centro-custo").is_enabled()
        )

        campo_centro = driver.find_element(By.ID, "centro-custo")
        Select(campo_centro).select_by_value(centro)

        espera.until(
            EC.frame_to_be_available_and_switch_to_it(
                (By.ID, "frame-observacao")
            )
        )

        try:
            observacao = espera.until(
                EC.presence_of_element_located((By.ID, "observacao"))
            )
            observacao.clear()
            observacao.send_keys(
                f"Aprovado pelo robo - RA {settings.RA}"
            )
        finally:
            driver.switch_to.default_content()

        abas_anteriores = set(driver.window_handles)

        driver.find_element(By.ID, "aprovar").click()

        espera.until(EC.alert_is_present())
        driver.switch_to.alert.accept()

        link_comprovante = espera.until(
            EC.element_to_be_clickable((By.ID, "link-comprovante"))
        )
        link_comprovante.click()

        espera.until(
            lambda d: len(d.window_handles) > len(abas_anteriores)
        )

        aba_comprovante = next(
            aba for aba in driver.window_handles
            if aba not in abas_anteriores
        )

        driver.switch_to.window(aba_comprovante)

        protocolo_elemento = espera.until(
            EC.presence_of_element_located((By.ID, "protocolo"))
        )

        espera.until(
            lambda d: d.find_element(By.ID, "protocolo").text.strip()
        )

        texto_protocolo = protocolo_elemento.text.strip()
        encontrado = re.search(
            r"(?:protocolo\s*[:#\-]?\s*)?([A-Z0-9][A-Z0-9\-]+)",
            texto_protocolo,
            re.IGNORECASE
        )

        protocolo = encontrado.group(1) if encontrado else texto_protocolo

        driver.close()
        driver.switch_to.window(aba_principal)

        return centro, protocolo

    finally:
        try:
            driver.switch_to.default_content()
            if aba_principal in driver.window_handles:
                driver.switch_to.window(aba_principal)
        except Exception:
            pass



def salvar_relatorio(resultados):
    pasta = Path(settings.SAIDA_DIR)
    pasta.mkdir(parents=True, exist_ok=True)

    caminho = pasta / "portal_aprovacoes.csv"

    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=["numero", "centro_custo", "status", "protocolo"]
        )
        escritor.writeheader()
        escritor.writerows(resultados)

    return caminho


def executar_portal():
    driver = None
    resultados = []

    try:
        driver = obter_driver()
        espera = WebDriverWait(driver, settings.TIMEOUT_SEGUNDOS)

        fazer_login(driver, espera)
        pendencias = coletar_pendencias(driver, espera)

        caminho_pendencias = Path(settings.SAIDA_DIR)
        caminho_pendencias.mkdir(parents=True, exist_ok=True)

        with (caminho_pendencias / "portal_pendencias.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as arquivo:
            campos = [
                "numero", "fornecedor", "cnpj",
                "categoria", "valor", "vencimento"
            ]
            escritor = csv.DictWriter(arquivo, fieldnames=campos)
            escritor.writeheader()
            escritor.writerows(pendencias)

        for item in pendencias:
            numero = item["numero"]
            valor = valor_decimal(item["valor"])

            if valor > settings.LIMITE_ALCADA:
                resultados.append({
                    "numero": numero,
                    "centro_custo": "",
                    "status": "AGUARDANDO_HUMANO",
                    "protocolo": ""
                })
                continue

            try:
                centro, protocolo = aprovar_fatura(
                    driver,
                    espera,
                    numero,
                    item["categoria"]
                )

                resultados.append({
                    "numero": numero,
                    "centro_custo": centro,
                    "status": "APROVADO",
                    "protocolo": protocolo
                })

                logger.info("Fatura do portal processada: %s", numero)

            except Exception:
                logger.exception("Falha ao aprovar fatura do portal: %s", numero)
                resultados.append({
                    "numero": numero,
                    "centro_custo": "",
                    "status": "ERRO",
                    "protocolo": ""
                })

        salvar_relatorio(resultados)
        return resultados

    except Exception:
        logger.exception("Falha na automação do portal")
        return 1

    finally:
        if driver is not None:
            driver.quit()
