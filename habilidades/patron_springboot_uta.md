---
nombre: patron_springboot_uta
categoria: universidad
descripcion: Guía y patrón obligatorio para proyectos Spring Boot estilo Estudiantes (sin comentarios ni CSS).
actualizado: 2026-11-11 11:45
---

# Habilidad: Patrón Spring Boot UTA (Estilo Estudiantes)

> **Categoría:** `universidad` | **Resumen:** Guía y patrón obligatorio para proyectos Spring Boot estilo Estudiantes (sin comentarios ni CSS).

## Procedimiento y Reglas

1. **Reglas Críticas Inquebrantables:**
   - **SIN COMENTARIOS:** Prohibido agregar comentarios en Java (`//`, `/* */`) o en HTML (`<!-- -->`).
   - **KISS Estricto:** Código minimalista, directo y sin sobre-ingeniería.
   - **SIN ESTILOS (NO CSS):** Prohibido usar CSS, estilos en línea (`style=""`), clases o librerías como Bootstrap/Tailwind. Usar exclusivamente etiquetas HTML nativas puras (`<form>`, `<label>`, `<input>`, `<br>`, `<button>`, `<table border="1">`).
2. **Stack Base:**
   - Java 21 + Spring Boot (Spring Data JPA, Spring Web MVC, Thymeleaf) + MySQL (`mysql-connector-j`).
   - `PhysicalNamingStrategyStandardImpl` e `ImplicitNamingStrategyLegacyJpaImpl` con `spring.jpa.hibernate.ddl-auto=update`.
3. **Entidad (`@Entity`):**
   - Columnas en camelCase con prefijo de entidad (ej. `estCedula`, `estNombre`).
   - Llave primaria `id` tipo `Integer` con `@GeneratedValue(strategy = GenerationType.IDENTITY)`.
   - Constructor vacío, constructor completo y getters/setters explícitos.
4. **Repositorio (`@Repository`) y Servicio (`@Service`):**
   - Repositorio extiende `JpaRepository<Entidad, Integer>`.
   - Servicio con inyección por constructor `@Autowired` y métodos: `listarTodos()`, `buscarPorId(Integer id)`, `guardar(Entidad e)`, `actualizar(Entidad e)` y `eliminar(Integer id)`.
5. **Controlador (`@Controller`) y Vista (`index.html`):**
   - 4 endpoints estándar en `@RequestMapping("/[recurso]")`: `GET /[recurso]`, `GET /[recurso]/editar/{id}`, `POST /[recurso]/guardar` y `GET /[recurso]/eliminar/{id}`.
   - Todo en una sola vista `index.html` con formulario superior y tabla inferior.
