from src.services.excel_service import ExcelService

excel_service = ExcelService()


def get_excel_service() -> ExcelService:
    return excel_service
