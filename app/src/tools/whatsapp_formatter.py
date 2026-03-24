# tools/whatsapp_formatter.py
"""
Utilidades para formatear mensajes para WhatsApp con emojis y Markdown.
Usado por todos los endpoints de SUMBOT para generar mensajes listos para enviar.
"""
from typing import List, Dict, Any, Optional


def format_stats_message(
    titulo: str,
    stats: Dict[str, Any],
    emoji_titulo: str = "📊",
    info_adicional: Optional[Dict[str, str]] = None
) -> str:
    """
    Formatea un mensaje de estadísticas para WhatsApp.
    
    Args:
        titulo: Título del mensaje
        stats: Diccionario con estadísticas (key: valor)
        emoji_titulo: Emoji para el título
        info_adicional: Info adicional antes de las stats
    
    Returns:
        Mensaje formateado para WhatsApp
    """
    msg = f"{emoji_titulo} *{titulo}*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Información adicional
    if info_adicional:
        for key, value in info_adicional.items():
            if value is not None:
                emoji = _get_emoji_for_key(key)
                msg += f"{emoji} *{key}:* {value}\n"
        msg += "\n"
    
    # Estadísticas principales
    for key, value in stats.items():
        if isinstance(value, dict):
            # Es un grupo de estadísticas
            msg += f"\n📋 *{key}:*\n"
            for sub_key, sub_value in value.items():
                msg += f"   • {sub_key}: *{sub_value}*\n"
        else:
            emoji = _get_emoji_for_key(key)
            msg += f"{emoji} *{key}:* {value}\n"
    
    msg += "\n━━━━━━━━━━━━━━━━━━━━\n"
    msg += "💡 _Datos actualizados en tiempo real_"
    
    return msg


def format_list_message(
    titulo: str,
    items: List[Dict[str, Any]],
    total: Optional[int] = None,
    emoji_titulo: str = "📋",
    info_adicional: Optional[Dict[str, str]] = None,
    show_pagination: bool = False,
    mostrando: Optional[int] = None
) -> str:
    """
    Formatea un mensaje con lista de items para WhatsApp.
    
    Args:
        titulo: Título del mensaje
        items: Lista de diccionarios con datos de items
        total: Total de items (para paginación)
        emoji_titulo: Emoji para el título
        info_adicional: Info adicional antes de la lista
        show_pagination: Si mostrar info de paginación
        mostrando: Cantidad de items mostrados
    
    Returns:
        Mensaje formateado para WhatsApp
    """
    msg = f"{emoji_titulo} *{titulo}*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Información adicional
    if info_adicional:
        for key, value in info_adicional.items():
            if value is not None:
                emoji = _get_emoji_for_key(key)
                msg += f"{emoji} *{key}:* {value}\n"
        msg += "\n"
    
    # Paginación
    if show_pagination and total is not None:
        mostrando = mostrando or len(items)
        msg += f"📊 *Total encontrado:* {total}\n"
        msg += f"👁️ *Mostrando:* {mostrando} de {total}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Lista de items
    if not items:
        msg += "❌ _No hay información para mostrar_\n"
    else:
        for i, item in enumerate(items, 1):
            msg += _format_list_item(i, item)
            msg += "\n"
    
    # Footer
    msg += "━━━━━━━━━━━━━━━━━━━━\n"
    if show_pagination and total and mostrando < total:
        msg += "💡 _Para ver más resultados, usa paginación_"
    else:
        msg += "💡 _Datos actualizados en tiempo real_"
    
    return msg


def format_vehicle_list_message(
    titulo: str,
    vehiculos: List[Dict[str, Any]],
    total: int,
    mostrando: int,
    info_adicional: Optional[Dict[str, str]] = None
) -> str:
    """
    Formatea un mensaje con lista de vehículos para WhatsApp.
    Formato específico para vehículos con VIN, marca, modelo, color, etc.
    
    Args:
        titulo: Título del mensaje
        vehiculos: Lista de vehículos
        total: Total de vehículos
        mostrando: Cantidad mostrada
        info_adicional: Info adicional
    
    Returns:
        Mensaje formateado para WhatsApp
    """
    msg = f"🚗 *{titulo}*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Información adicional
    if info_adicional:
        for key, value in info_adicional.items():
            if value:
                emoji = _get_emoji_for_key(key)
                msg += f"{emoji} *{key}:* {value}\n"
        msg += "\n"
    
    # Resumen
    msg += f"📊 *Total encontrado:* {total}\n"
    msg += f"👁️ *Mostrando:* {mostrando} de {total}\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Lista de vehículos
    if not vehiculos:
        msg += "❌ _No hay vehículos para mostrar_\n"
    else:
        for i, v in enumerate(vehiculos, 1):
            msg += f"*{i}.* 🚙 *VIN:* `{v.get('vin', 'N/A')}`\n"
            
            # Marca, Modelo, Color
            marca = v.get('marca', 'N/A')
            modelo = v.get('modelo', 'N/A')
            color = v.get('color', 'N/A')
            msg += f"   🏷️ {marca} {modelo}\n"
            msg += f"   🎨 _Color:_ {color}\n"
            
            # Información específica
            if 'fecha_planificada' in v:
                msg += f"   📅 _Planificado:_ {v['fecha_planificada']}\n"
            
            if 'dias_retraso' in v:
                dias = v['dias_retraso']
                emoji = "🔴" if dias > 5 else "🟡" if dias > 0 else "🟢"
                msg += f"   {emoji} _Retraso:_ *{dias} días*\n"
            
            if 'delta' in v and 'dias_retraso' not in v:
                delta = v['delta']
                if delta > 0:
                    msg += f"   ⏰ _Delta:_ {delta} días\n"
                elif delta < 0:
                    msg += f"   ⏰ _Delta:_ {abs(delta)} días (futuro)\n"
                else:
                    msg += f"   ⏰ _Delta:_ Hoy\n"
            
            if 'ubicacion' in v:
                msg += f"   📍 _Ubicación:_ {v['ubicacion']}\n"
            elif 'ubicacion_actual' in v:
                msg += f"   📍 _Ubicación:_ {v['ubicacion_actual']}\n"
            
            if 'proceso' in v:
                msg += f"   ⚙️ _Proceso:_ {v['proceso']}\n"
            
            if 'tipo' in v:
                tipo = v['tipo']
                emoji = "⚠️" if tipo == "Retraso" else "📋"
                msg += f"   {emoji} _Tipo:_ {tipo}\n"
            
            msg += "\n"
    
    # Footer
    msg += "━━━━━━━━━━━━━━━━━━━━\n"
    msg += "💡 _Para ver más resultados, usa paginación_"
    
    return msg


def _format_list_item(index: int, item: Dict[str, Any]) -> str:
    """Formatea un item de lista."""
    msg = f"*{index}.* "
    
    # Buscar campo principal (nombre, zona, proceso, etc.)
    main_field = None
    for key in ['nombre', 'zona', 'proceso', 'ubicacion', 'tipo', 'modelo']:
        if key in item:
            main_field = item[key]
            break
    
    if main_field:
        msg += f"*{main_field}*\n"
    
    # Agregar otros campos
    for key, value in item.items():
        if key in ['nombre', 'zona', 'proceso', 'ubicacion', 'tipo', 'modelo']:
            continue  # Ya usado como principal
        
        emoji = _get_emoji_for_key(key)
        if isinstance(value, (int, float)):
            msg += f"   {emoji} _{key.replace('_', ' ').title()}:_ *{value}*\n"
        else:
            msg += f"   {emoji} _{key.replace('_', ' ').title()}:_ {value}\n"
    
    return msg


def _get_emoji_for_key(key: str) -> str:
    """Retorna el emoji apropiado según la clave."""
    key_lower = key.lower()
    
    emoji_map = {
        'fecha': '📅',
        'zona': '📍',
        'ubicacion': '📍',
        'proceso': '⚙️',
        'total': '📊',
        'cantidad': '🔢',
        'count': '🔢',
        'promedio': '📈',
        'max': '🔝',
        'min': '⬇️',
        'retraso': '⏰',
        'dias': '📆',
        'modelo': '🏷️',
        'marca': '🏷️',
        'color': '🎨',
        'vin': '🚙',
        'dealer': '🏢',
        'concesionario': '🏢',
        'usuario': '👤',
        'estado': '📋',
        'tipo': '📋',
        'listos': '✅',
        'pendiente': '⏳',
        'completado': '✅',
        'rechazado': '❌',
        'archivo': '📄',
        'reporte': '📄',
        'hora': '🕐',
        'productividad': '📈',
        'eficiencia': '⚡',
    }
    
    for keyword, emoji in emoji_map.items():
        if keyword in key_lower:
            return emoji
    
    return '•'  # Default


def format_error_message(error: str) -> str:
    """Formatea un mensaje de error para WhatsApp."""
    msg = "❌ *ERROR*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    msg += f"⚠️ {error}\n\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n"
    msg += "💡 _Intenta con otro comando o contacta a soporte_"
    return msg


def format_success_message(titulo: str, mensaje: str) -> str:
    """Formatea un mensaje de éxito para WhatsApp."""
    msg = f"✅ *{titulo}*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    msg += f"{mensaje}\n\n"
    msg += "━━━━━━━━━━━━━━━━━━━━"
    return msg
