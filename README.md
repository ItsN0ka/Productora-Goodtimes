# Productora GoodTimes

Aplicación web desarrollada con Django para administrar las cotizaciones y la operación de una productora de eventos. El sistema tiene vistas diferenciadas para clientes, trabajadores y administradores.

## Funcionalidades principales

### Clientes
- Crear una cuenta e iniciar o cerrar sesión.
- Enviar solicitudes de cotización con los datos del evento y de contacto.
- Consultar los horarios disponibles antes de enviar una solicitud.
- Revisar el estado y la respuesta de cada cotización.
- Aceptar o rechazar una propuesta, o cancelar una solicitud pendiente.
- Consultar los eventos asociados a sus cotizaciones aceptadas.

### Administradores
- Revisar y responder solicitudes de cotización.
- Preparar propuestas con servicios e implementos, incluyendo sus cantidades y precios.
- Administrar eventos, participantes, pagos y resúmenes.
- Consultar y gestionar inventario, movimientos de stock y mantenimientos.
- Consultar cuentas por cobrar y pagos de trabajadores.
- Descargar informes de eventos en PDF.

### Trabajadores
- Consultar los eventos en los que están asignados.
- Ver la información de su participación y los implementos que se utilizarán en cada evento.

## Aplicaciones Django

| Aplicación | Responsabilidad |
| --- | --- |
| `eventos` | Eventos, servicios, implementos, inventario, mantenimientos, participaciones y pagos. También contiene el panel de administración y las vistas de trabajadores. |
| `cotizaciones` | Solicitudes de clientes, disponibilidad de horarios y preparación, envío y respuesta de cotizaciones. |
| `registro` | Registro de usuarios, inicio y cierre de sesión, y control de acceso por rol. |
| `productora` | Configuración del proyecto y rutas principales de Django. |

## Estructura del proyecto

```text
productora/
├── cotizaciones/
│   ├── migrations/       # Migraciones de la aplicación
│   ├── static/           # CSS y JavaScript de cotizaciones
│   └── templates/        # Plantillas para clientes y administradores
├── eventos/
│   ├── migrations/
│   ├── static/           # Recursos estáticos de eventos
│   ├── templates/        # Plantillas de eventos, inventario y paneles
│   ├── forms.py
│   ├── models.py
│   ├── urls.py
│   └── views.py
├── registro/
│   ├── migrations/
│   ├── templates/
│   ├── forms.py
│   ├── urls.py
│   └── views.py
├── productora/           # Configuración y rutas globales
├── .env.example          # Plantilla de variables de entorno
├── manage.py
├── Pipfile
├── requirements.txt
└── README.md
```

## Requisitos

- Python 3.13 o una versión compatible con las dependencias del proyecto.
- Pipenv.
- Git.

## Instalación en Windows

1. Clona el repositorio y entra a la carpeta que contiene `manage.py`:

   ```powershell
   git clone https://github.com/ItsN0ka/Productora-Goodtimes.git
   cd Productora-Goodtimes/productora
   ```

   Si el repositorio ya está clonado, abre una terminal en la carpeta del proyecto donde se encuentra `manage.py`.

2. Instala las dependencias y activa el entorno virtual:

   ```powershell
   pipenv install -r requirements.txt
   pipenv shell
   ```

3. Crea el archivo `.env` a partir de la plantilla:

   ```powershell
   Copy-Item .env.example .env
   ```

   Abre `.env` y configura una clave secreta propia. Para desarrollo local, las variables tienen esta forma:

   ```env
   SECRET_KEY=escribe-aqui-una-clave-secreta
   DEBUG=True
   ALLOWED_HOST=127.0.0.1,localhost
   ```

   La configuración actual de Django lee `ALLOWED_HOST` (singular). Asegúrate de que el nombre de esa variable en `.env` coincida con el que lee `productora/settings.py`.

4. Aplica las migraciones y, si lo necesitas, crea un usuario administrador:

   ```powershell
   python manage.py migrate
   python manage.py createsuperuser
   ```

5. Inicia el servidor local:

   ```powershell
   python manage.py runserver
   ```

6. Abre [http://127.0.0.1:8000/](http://127.0.0.1:8000/) en el navegador.

> `DEBUG=True` es para desarrollo local. Antes de publicar el proyecto, utiliza una clave secreta privada, configura los hosts permitidos y desactiva el modo de depuración.

## Rutas principales

| Ruta | Uso |
| --- | --- |
| `/` | Inicio y acceso según el rol del usuario. |
| `/cuentas/registro/` | Registro de usuario. |
| `/cuentas/iniciar_sesion/` | Inicio de sesión. |
| `/cotizar/` | Cotizaciones del cliente. |
| `/cotizar/solicitudes/` | Solicitudes para administración. |
| `/eventos/` | Gestión de eventos. |
| `/resumenes/` | Resúmenes de eventos. |
| `/inventario/implementos/` | Inventario de implementos. |
| `/inventario/mantenimiento/` | Mantenimientos de implementos. |
| `/admin/` | Administración de Django. |

Las vistas disponibles dependen del inicio de sesión y del rol asignado al usuario.

## Historias de usuario registradas

- **HU31:** El cliente puede ingresar a su perfil.
- **HU32:** El cliente puede visualizar sus eventos realizados.
- **HU33:** El cliente puede consultar los detalles de cada evento asociado.
- **HU34:** El cliente puede solicitar una cotización desde su perfil.
- **HU35:** El trabajador puede ingresar a su perfil y consultar los eventos en los que está asignado.
- **HU36:** El administrador puede consultar el historial de eventos.
- **HU37:** El administrador puede consultar el resumen de un evento y descargarlo en PDF.
- **HU38:** El administrador puede registrar y consultar pagos de trabajadores.
- **HU39:** El administrador puede registrar y consultar pagos de eventos.
- **HU40:** El administrador puede consultar las cuentas por cobrar.

> La historia de cuentas por cobrar aparecía con el identificador HU39 duplicado en el registro anterior; aquí se identifica como HU40 para mantener la secuencia.

## Distribución de trabajo registrada

| Gestor o módulo | Historias de usuario | Responsables | Rama registrada |
| --- | --- | --- | --- |
| Vista estática de la página principal | HU01–HU04 | Johans Toledo / Pablo Díaz | `feature/Jtoledo` |
| Gestor de cotizaciones | HU05–HU17 | Pablo Díaz / Jarbi Lunas | `feature/pdiaz` / `feature/jluna` |
| Perfil de clientes y trabajadores | HU31–HU35 | Jarbi Lunas / Pablo Díaz | `feature/jluna` |
| Historial y panel de administración | HU18–HU40 | Johans Toledo / Pablo Díaz | `feature/Jtoledo` / `feature/pdiaz` |

## Tecnologías

- Python
- Django
- SQLite para desarrollo local
- Django Crispy Forms y Bootstrap 5
- ReportLab para generación de documentos PDF

## Notas

- La base SQLite local (`db.sqlite3`) y el archivo `.env` no deben compartirse como parte del repositorio.
- Las migraciones describen los cambios de estructura de la base de datos y deben incluirse en los commits cuando se agreguen o modifiquen modelos.
- Los archivos CSS y JavaScript de cada aplicación se encuentran en su carpeta `static/`.
