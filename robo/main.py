import argparse
import importlib
import logging
import sys

from config import settings
from modules.logging_config import configurar_logging
from modules.estado import EstadoExecucao

logger = logging.getLogger(__name__)

MODULOS = {
    "lote": ("modules.lotes", (
        "executar_lotes", "executar_lote", "processar_lotes",
        "processar_lote", "executar"
    )),
    "catalogo": ("modules.catalogo", ("executar_catalogo", "executar")),
    "faturas": ("modules.faturas", ("executar_faturas", "executar")),
    "erp": ("modules.erp", ("executar_erp", "executar")),
    "portal": ("modules.portal", ("executar_portal", "executar")),
    "desktop": ("modules.desktop", ("executar_desktop", "executar")),
    "email": ("modules.email", ("executar_email", "executar")),
}

ORDEM_TUDO = ("lote", "catalogo", "faturas", "erp", "portal", "email")


def executar_modulo(nome):
    if nome not in MODULOS:
        logger.error("Comando desconhecido: %s", nome)
        return 2

    modulo_nome, funcoes = MODULOS[nome]

    try:
        modulo = importlib.import_module(modulo_nome)
    except Exception:
        logger.exception("Não foi possível carregar o módulo %s", modulo_nome)
        return 1

    funcao = next(
        (getattr(modulo, candidato) for candidato in funcoes
         if callable(getattr(modulo, candidato, None))),
        None,
    )

    if funcao is None:
        logger.error(
            "Nenhuma função de execução encontrada em %s. "
            "Funções procuradas: %s",
            modulo_nome, ", ".join(funcoes)
        )
        return 1

    logger.info("Iniciando etapa: %s", nome)
    try:
        resultado = funcao()
        if isinstance(resultado, int):
            codigo = resultado
        elif nome == "portal":
            codigo = 0 if resultado else 1
        else:
            codigo = 0
        if codigo == 0:
            logger.info("Etapa %s concluída.", nome)
        else:
            logger.error("Etapa %s terminou com código %s.", nome, codigo)
        return codigo
    except KeyboardInterrupt:
        logger.warning("Etapa %s interrompida.", nome)
        return 130
    except Exception:
        logger.exception("Erro durante a etapa %s.", nome)
        return 1


def executar_tudo(limpar_estado=False):
    estado = EstadoExecucao()

    if limpar_estado:
        estado.limpar()
        logger.warning("Estado anterior apagado.")

    falhas = []

    for etapa in ORDEM_TUDO:
        if estado.concluida(etapa):
            logger.info("Etapa %s já concluída; ignorando.", etapa)
            continue

        codigo = executar_modulo(etapa)

        if codigo == 0:
            estado.marcar_concluida(etapa)
        else:
            falhas.append((etapa, codigo))
            logger.error(
                "Etapa %s não foi concluída. As próximas etapas serão avaliadas.",
                etapa
            )

    if falhas:
        for etapa, codigo in falhas:
            logger.error("Falha: %s (código %s)", etapa, codigo)
        return 1

    logger.info("Fluxo completo finalizado.")
    return 0


def mostrar_menu():
    print("\n========== RPA CONTAFÁCIL ==========")
    print("1 - Processar lotes de pagamento")
    print("2 - Consultar catálogo")
    print("3 - Processar faturas PDF")
    print("4 - Lançar faturas no ERP")
    print("5 - Aprovar faturas no portal")
    print("6 - Automação ERP desktop")
    print("7 - Enviar e-mail de resumo")
    print("8 - Executar fluxo completo")
    print("9 - Exibir configurações")
    print("0 - Sair")
    print("====================================")


def menu_interativo():
    comandos = {
        "1": "lote",
        "2": "catalogo",
        "3": "faturas",
        "4": "erp",
        "5": "portal",
        "6": "desktop",
        "7": "email",
    }

    while True:
        mostrar_menu()
        opcao = input("Escolha uma opção: ").strip()

        if opcao == "0":
            print("Encerrando o RPA ContaFácil.")
            return 0

        if opcao == "8":
            codigo = executar_tudo()
        elif opcao == "9":
            settings.exibir_configuracoes()
            continue
        elif opcao in comandos:
            codigo = executar_modulo(comandos[opcao])
        else:
            print("Opção inválida.")
            continue

        print(f"Execução encerrada com código: {codigo}")


def main():
    configurar_logging()

    parser = argparse.ArgumentParser(
        description="Robô de automação de contas a pagar ContaFácil."
    )
    parser.add_argument(
        "comando",
        nargs="?",
        choices=[
            "config", "lote", "catalogo", "faturas", "erp",
            "portal", "desktop", "email", "tudo"
        ],
    )
    parser.add_argument(
        "--limpar-estado",
        action="store_true",
        help="Apaga o estado salvo antes de executar o fluxo completo."
    )
    args = parser.parse_args()

    if args.comando is None:
        if args.limpar_estado:
            parser.error("--limpar-estado só pode ser usado com o comando tudo.")
        return menu_interativo()

    if args.comando == "config":
        settings.exibir_configuracoes()
        return 0

    if args.comando == "tudo":
        return executar_tudo(args.limpar_estado)

    if args.limpar_estado:
        parser.error("--limpar-estado só pode ser usado com o comando tudo.")

    return executar_modulo(args.comando)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        logging.getLogger(__name__).warning("Execução interrompida.")
        sys.exit(130)
    except Exception:
        logging.getLogger(__name__).exception("Erro inesperado.")
        sys.exit(1)
