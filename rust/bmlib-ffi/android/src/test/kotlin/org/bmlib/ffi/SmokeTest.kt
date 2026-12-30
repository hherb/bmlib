// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

package org.bmlib.ffi

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The library's own Kotlin against the host build: the Swift package's smoke tests, in Kotlin. */
class SmokeTest {
    private fun expected(name: String): String =
        requireNotNull(System.getenv(name)) { "$name is not set" }

    @Test
    fun theBuildIsTheOneExpected() {
        val info = bmlibBuildInfo()
        assertEquals(expected("BMLIB_EXPECT_VERSION"), info.version)
        assertEquals(expected("BMLIB_EXPECT_COMMIT"), info.commit)
        assertFalse("built from uncommitted changes under rust/", info.dirty)
    }

    @Test
    fun parsesAnArticle() {
        val article =
            """
            <article><front><article-meta><title-group>
            <article-title>A smoke test: 5 &lt; 6 µg</article-title>
            </title-group></article-meta></front></article>
            """.trimIndent()
        assertEquals("A smoke test: 5 < 6 µg", parseJatsBytes(article.toByteArray()).title)
    }

    @Test
    fun aLibraryErrorReadsAsBmlibsText() {
        val error =
            assertThrows(LibraryException::class.java) { PaperLibrary.open("/no/such/folder") }
        assertTrue(error.toString(), error.toString().contains("/no/such/folder"))
        assertFalse(error.toString(), error.toString().contains("LibraryException"))
    }
}
